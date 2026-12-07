from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    MaterialPreco,
    HistoricoPreco,
    ImportacaoPreco,
    ItemImportacaoPreco,
)


# ==========================================
# ATUALIZAÇÃO SEGURA DE PREÇOS
# ==========================================

@transaction.atomic
def atualizar_preco(
    material_id,
    novo_preco,
    usuario=None,
    importacao=None,
):
    material = (
        MaterialPreco.objects
        .select_for_update()
        .get(pk=material_id)
    )

    # Converte e valida o preço.
    try:
        novo_preco = Decimal(str(novo_preco))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError("Preço inválido.")

    if not novo_preco.is_finite() or novo_preco < 0:
        raise ValidationError(
            "O preço deve ser um número válido "
            "e não negativo."
        )

    if novo_preco.as_tuple().exponent < -2:
        raise ValidationError(
            "O preço deve ter no máximo "
            "duas casas decimais."
        )

    # Valida a origem da alteração.
    if importacao is not None:
        if not isinstance(importacao, ImportacaoPreco):
            raise ValidationError(
                "Referência de importação inválida."
            )

        if importacao.pk is None:
            raise ValidationError(
                "A importação precisa estar salva."
            )

        if not ImportacaoPreco.objects.filter(
            pk=importacao.pk,
            status="PENDENTE",
        ).exists():
            raise ValidationError(
                "A importação não está pendente "
                "ou não existe."
            )

    preco_anterior = material.preco_atual

    if preco_anterior == novo_preco:
        return material

    # Atualiza o material.
    material.preco_atual = novo_preco
    material.full_clean()
    material.save(update_fields=["preco_atual"])

    # Preserva o histórico da alteração.
    HistoricoPreco.objects.create(
        material=material,
        preco_anterior=preco_anterior,
        preco_novo=novo_preco,
        importacao=importacao,
        alterado_por=(
            usuario
            if usuario is not None
            and usuario.is_authenticated
            else None
        ),
    )

    return material


# ==========================================
# REVERSÃO SEGURA DE IMPORTAÇÕES
# ==========================================

@transaction.atomic
def reverter_importacao(importacao_id, usuario=None):
    """
    Restaura preços anteriores e desativa materiais
    criados pela importação, preservando os cadastros.

    Qualquer erro desfaz todas as gravações da operação.
    """

    try:
        importacao = (
            ImportacaoPreco.objects
            .select_for_update()
            .get(pk=importacao_id)
        )
    except ImportacaoPreco.DoesNotExist as erro:
        raise ValidationError(
            "Importação não encontrada."
        ) from erro

    if importacao.status != "CONCLUIDA":
        raise ValidationError(
            "Somente importações concluídas "
            "podem ser revertidas."
        )

    itens = list(
        ItemImportacaoPreco.objects
        .select_for_update()
        .filter(importacao=importacao)
        .order_by("material_id")
    )

    if not itens:
        raise ValidationError(
            "Esta importação não possui itens."
        )

    materiais = {
        material.pk: material
        for material in (
            MaterialPreco.objects
            .select_for_update()
            .filter(
                pk__in=[
                    item.material_id
                    for item in itens
                ]
            )
            .order_by("pk")
        )
    }

    conflitos = []

    # ==================================
    # VALIDAÇÃO ANTES DAS GRAVAÇÕES
    # ==================================

    for item in itens:
        material = materiais[item.material_id]
        identificacao = str(material)

        if (
            not item.criado_na_importacao
            and item.preco_anterior is None
        ):
            conflitos.append(
                f"{identificacao}: preço anterior ausente."
            )

        if (
            item.criado_na_importacao
            and item.preco_anterior is not None
        ):
            conflitos.append(
                f"{identificacao}: o item está marcado "
                "como novo, mas possui preço anterior."
            )

        if material.preco_atual != item.preco_novo:
            conflitos.append(
                f"{identificacao}: o preço atual "
                "não corresponde ao preço importado."
            )

        historico_posterior = (
            HistoricoPreco.objects
            .filter(
                material_id=material.pk,
                alterado_em__gt=importacao.realizada_em,
            )
            .exclude(importacao_id=importacao.pk)
            .exists()
        )

        if historico_posterior:
            conflitos.append(
                f"{identificacao}: há alteração "
                "posterior no histórico."
            )

        # Bloqueia outra importação registrada depois,
        # mesmo que ela tenha mantido o mesmo preço.
        importacao_posterior = (
            ItemImportacaoPreco.objects
            .filter(
                material_id=material.pk,
                pk__gt=item.pk,
            )
            .exclude(importacao_id=importacao.pk)
            .exists()
        )

        if importacao_posterior:
            conflitos.append(
                f"{identificacao}: o material aparece "
                "em outra importação registrada depois."
            )

        if item.criado_na_importacao and not material.ativo:
            conflitos.append(
                f"{identificacao}: o material criado "
                "pela importação já está inativo."
            )

    if conflitos:
        raise ValidationError(conflitos)

    # ==================================
    # EXECUÇÃO DA REVERSÃO
    # ==================================

    restaurados = 0
    desativados = 0
    sem_alteracao = 0
    ids_desativados = []

    for item in itens:
        material = materiais[item.material_id]

        if item.criado_na_importacao:
            # Mantém o cadastro e seus vínculos.
            material.ativo = False
            material.save(update_fields=["ativo"])

            desativados += 1
            ids_desativados.append(str(material.pk))

        elif item.preco_anterior != item.preco_novo:
            # Registra um novo histórico de restauração.
            atualizar_preco(
                material_id=material.pk,
                novo_preco=item.preco_anterior,
                usuario=usuario,
            )

            restaurados += 1

        else:
            sem_alteracao += 1

    # ==================================
    # REGISTRO DA CONCLUSÃO
    # ==================================

    usuario_id = (
        usuario.pk
        if usuario is not None
        and usuario.is_authenticated
        else None
    )

    registro = (
        f"Reversão concluída em {timezone.now().isoformat()}. "
        f"Usuário ID: {usuario_id}. "
        f"Preços restaurados: {restaurados}. "
        f"Materiais desativados: {desativados}. "
        f"Sem alteração: {sem_alteracao}. "
        f"IDs desativados: "
        f"{', '.join(ids_desativados) or 'nenhum'}."
    )

    importacao.observacoes = "\n".join(
        texto
        for texto in (
            importacao.observacoes,
            registro,
        )
        if texto
    )

    importacao.status = "REVERTIDA"
    importacao.save(
        update_fields=[
            "status",
            "observacoes",
        ]
    )

    return {
        "importacao_id": importacao.pk,
        "restaurados": restaurados,
        "desativados": desativados,
        "sem_alteracao": sem_alteracao,
    }