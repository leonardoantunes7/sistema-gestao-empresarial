"""Regras comerciais. Toda alteração de documento passa por estes serviços."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from .models import (
    Cliente,
    MaterialPreco,
    Orcamento,
    ItemOrcamento,
    Pedido,
    ItemPedido,
    EventoComercial,
)
from .operacoes import baixar_estoque_pedido, devolver_estoque_pedido

CENTAVO = Decimal("0.01")
LIMITE = Decimal("1000000000000")


def _numero(valor, casas, positivo=False):
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError, TypeError) as erro:
        raise ValidationError("Valor numérico inválido.") from erro
    if (
        not numero.is_finite()
        or numero < 0
        or (positivo and numero == 0)
        or numero.as_tuple().exponent < -casas
    ):
        raise ValidationError(
            "Quantidade ou preço inválido; confira as casas decimais."
        )
    return numero


def _usuario(usuario):
    if usuario is None or not usuario.is_authenticated:
        raise ValidationError("Entre no sistema para alterar documentos.")
    return usuario


def _bloquear(modelo, pk, versao):
    if connection.vendor == "sqlite":
        modelo.objects.filter(pk=pk).update(versao=F("versao"))
    objeto = modelo.objects.select_for_update().get(pk=pk)
    if objeto.na_lixeira:
        raise ValidationError("Restaure o documento da lixeira antes de alterá-lo.")
    if versao is None or objeto.versao != int(versao):
        raise ValidationError(
            "Este documento foi alterado em outra aba. Reabra a página antes de continuar."
        )
    return objeto


def _evento(orcamento, usuario, descricao, pedido=None):
    EventoComercial.objects.create(
        orcamento=orcamento, pedido=pedido, usuario=usuario, descricao=descricao
    )


def _cliente_snapshot(orcamento, cliente):
    orcamento.cliente = cliente
    orcamento.cliente_nome = cliente.nome
    orcamento.cliente_documento = cliente.cpf_cnpj
    orcamento.cliente_telefone = cliente.telefone
    orcamento.cliente_endereco = ", ".join(
        str(v)
        for v in [
            cliente.logradouro,
            cliente.endereco,
            cliente.bairro,
            cliente.cidade,
            cliente.estado,
            cliente.cep,
        ]
        if v
    )


@transaction.atomic
def salvar_orcamento(dados, itens, usuario, orcamento_id=None):
    usuario = _usuario(usuario)
    if orcamento_id:
        objeto = _bloquear(Orcamento, orcamento_id, dados.get("versao"))
        if objeto.status != "RASCUNHO":
            raise ValidationError("Somente rascunhos podem ser editados.")
    else:
        objeto = Orcamento(criado_por=usuario)
    cliente = Cliente.objects.select_for_update().get(pk=dados["cliente"].pk)
    if not cliente.ativo:
        raise ValidationError("O cliente está inativo.")
    if dados["validade"] < timezone.localdate():
        raise ValidationError("A validade não pode estar no passado.")
    if not objeto.pk or objeto.cliente_id != cliente.pk:
        _cliente_snapshot(objeto, cliente)
    linhas, subtotal = [], Decimal("0.00")
    itens = [i for i in itens if i and not i.get("DELETE")]
    if not 1 <= len(itens) <= 100:
        raise ValidationError("Informe entre 1 e 100 itens.")
    materiais = {
        m.pk: m
        for m in MaterialPreco.objects.select_for_update()
        .select_related("tabela")
        .filter(pk__in=[i["material"].pk for i in itens])
        .order_by("pk")
    }
    for item in itens:
        material = materiais.get(item["material"].pk)
        if material is None or not material.ativo or not material.tabela.ativa:
            raise ValidationError("Há material ou tabela inativa. Revise os itens.")
        quantidade = _numero(item["quantidade"], 3, positivo=True)
        if (
            material.unidade == "UNIDADE"
            and quantidade != quantidade.to_integral_value()
        ):
            raise ValidationError("Produtos por unidade exigem quantidade inteira.")
        preco = item.get("preco_unitario")
        modo_preco = item.get("modo_preco") or ""
        if modo_preco and (modo_preco not in ("MEDIDA", "FIXO", "METRO", "PECA_METRO") or not material.permite_modo_metragem):
            raise ValidationError("A escolha de cobrança está disponível apenas para COND por metro.")
        if modo_preco in ("METRO", "PECA_METRO") and preco is None:
            raise ValidationError("Informe o valor por metro do COND.")
        preco_fixo = material.preco_atual if modo_preco == "PECA_METRO" else None
        somente_metragem = modo_preco == "MEDIDA" or (
            not modo_preco and material.unidade == "METRO" and material.somente_metragem and preco is None
        )
        if somente_metragem:
            preco = Decimal("0.00")
        else:
            preco = material.preco_atual if preco is None else _numero(preco, 2)
        total = (quantidade * preco + (preco_fixo or 0)).quantize(CENTAVO, rounding=ROUND_HALF_UP)
        if total >= LIMITE:
            raise ValidationError("O total do item excede o limite permitido.")
        linha = ItemOrcamento(
            material=material,
            descricao=str(material),
            unidade=material.unidade,
            quantidade=quantidade,
            somente_metragem=somente_metragem,
            preco_unitario=preco,
            preco_fixo=preco_fixo,
            total=total,
        )
        linhas.append(linha)
        subtotal += total
    percentual = dados.get("desconto_percentual")
    if percentual is not None:
        percentual = _numero(percentual, 2)
        if percentual > 100:
            raise ValidationError("O desconto deve estar entre 0% e 100%.")
        desconto = (subtotal * percentual / 100).quantize(
            CENTAVO, rounding=ROUND_HALF_UP,
        )
    elif "desconto" in dados:
        desconto = _numero(dados["desconto"], 2)
    elif objeto.pk and objeto.desconto_percentual is None:
        desconto = objeto.desconto
    else:
        percentual, desconto = Decimal("0.00"), Decimal("0.00")
    objeto.desconto_percentual = percentual
    frete = _numero(dados["frete"], 2)
    if desconto > subtotal:
        raise ValidationError("O desconto não pode superar o subtotal dos itens.")
    objeto.validade = dados["validade"]
    objeto.observacoes = dados.get("observacoes", "")
    objeto.subtotal, objeto.desconto, objeto.frete = subtotal, desconto, frete
    objeto.total = subtotal - desconto + frete
    if objeto.pk:
        objeto.versao += 1
    objeto.full_clean()
    objeto.save()
    objeto.itens.all().delete()
    for linha in linhas:
        linha.orcamento = objeto
        linha.full_clean()
        linha.save()
    _evento(objeto, usuario, "Rascunho salvo; valores calculados no servidor.")
    return objeto


@transaction.atomic
def mudar_orcamento(pk, acao, versao, usuario):
    usuario = _usuario(usuario)
    objeto = _bloquear(Orcamento, pk, versao)
    destinos = {
        "emitir": ("RASCUNHO", "EMITIDO"),
        "aprovar": ("EMITIDO", "APROVADO"),
        "rejeitar": ("EMITIDO", "REJEITADO"),
    }
    if acao == "cancelar":
        if (
            objeto.status not in ["RASCUNHO", "EMITIDO", "APROVADO"]
            or Pedido.objects.filter(orcamento=objeto).exists()
        ):
            raise ValidationError(
                "Este orçamento não pode ser cancelado. Se já virou pedido, use o cancelamento do pedido."
            )
        destino = "CANCELADO"
    else:
        regra = destinos.get(acao)
        if regra is None or objeto.status != regra[0]:
            raise ValidationError("Esta alteração de situação não é permitida.")
        destino = regra[1]
        if acao == "emitir" and objeto.itens.filter(somente_metragem=True).exists():
            raise ValidationError("Informe o preço dos itens pendentes antes de emitir. O rascunho pode ser impresso com a metragem.")
        if acao in ["emitir", "aprovar"] and objeto.validade < timezone.localdate():
            raise ValidationError(
                "O orçamento venceu. Não é possível emitir ou aprovar."
            )
        if not objeto.itens.exists():
            raise ValidationError("O orçamento não possui itens.")
    objeto.status = destino
    objeto.versao += 1
    objeto.save(update_fields=["status", "versao", "atualizado_em"])
    _evento(objeto, usuario, f"Situação do orçamento: {objeto.get_status_display()}.")
    return objeto


@transaction.atomic
def converter_em_pedido(pk, versao, usuario):
    usuario = _usuario(usuario)
    objeto = _bloquear(Orcamento, pk, versao)
    existente = Pedido.objects.filter(orcamento=objeto).first()
    if existente:
        if existente.na_lixeira:
            raise ValidationError("O pedido já existe na lixeira. Restaure-o para continuar.")
        return existente
    if objeto.status != "APROVADO":
        raise ValidationError("Aprove o orçamento antes de gerar o pedido.")
    if objeto.validade < timezone.localdate():
        raise ValidationError("O orçamento venceu. Não é possível gerar o pedido.")
    if not objeto.itens.exists():
        raise ValidationError("O orçamento não possui itens.")
    pedido = Pedido(
        orcamento=objeto,
        cliente=objeto.cliente,
        criado_por=usuario,
        cliente_nome=objeto.cliente_nome,
        cliente_documento=objeto.cliente_documento,
        cliente_telefone=objeto.cliente_telefone,
        cliente_endereco=objeto.cliente_endereco,
        subtotal=objeto.subtotal,
        desconto=objeto.desconto,
        frete=objeto.frete,
        total=objeto.total,
        observacoes=objeto.observacoes,
    )
    pedido.full_clean()
    pedido.save()
    itens = list(objeto.itens.select_related("material"))
    baixar_estoque_pedido(pedido, itens)
    for item in itens:
        ItemPedido.objects.create(
            pedido=pedido,
            material=item.material,
            descricao=item.descricao,
            unidade=item.unidade,
            quantidade=item.quantidade,
            preco_unitario=item.preco_unitario,
            preco_fixo=item.preco_fixo,
            total=item.total,
        )
    _evento(
        objeto,
        usuario,
        f"Pedido PED-{pedido.pk} gerado a partir do orçamento aprovado.",
        pedido,
    )
    return pedido


@transaction.atomic
def alterar_pedido(pk, dados, usuario, destino=None):
    usuario = _usuario(usuario)
    pedido = _bloquear(Pedido, pk, dados.get("versao"))
    if destino == "CANCELADO" and pedido.pagamentos.filter(na_lixeira=False).exists():
        raise ValidationError("Envie os recebimentos do pedido à lixeira antes de cancelá-lo.")
    if pedido.status in ["ENTREGUE", "CANCELADO"]:
        raise ValidationError(
            "Pedidos entregues ou cancelados não podem ser alterados."
        )
    if destino:
        proximos = {
            "ABERTO": "EM_PRODUCAO",
            "EM_PRODUCAO": "PRONTO",
            "PRONTO": "ENTREGUE",
        }
        if destino != "CANCELADO" and proximos.get(pedido.status) != destino:
            raise ValidationError(
                "Avance uma etapa por vez: aberto, em produção, pronto e entregue."
            )
        if destino == "CANCELADO":
            devolver_estoque_pedido(pedido)
        pedido.status = destino
        descricao = f"Situação do pedido: {pedido.get_status_display()}."
    else:
        pedido.previsao_entrega = dados.get("previsao_entrega")
        pedido.observacoes = dados.get("observacoes", "")
        descricao = "Previsão de entrega e observações atualizadas."
    pedido.versao += 1
    pedido.full_clean()
    pedido.save()
    _evento(pedido.orcamento, usuario, descricao, pedido)
    return pedido
