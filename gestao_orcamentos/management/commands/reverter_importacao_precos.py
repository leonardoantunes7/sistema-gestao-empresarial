from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gestao_orcamentos.management.commands.importar_precos import (
    criar_backup,
)
from gestao_orcamentos.models import (
    ImportacaoPreco,
    ItemImportacaoPreco,
    HistoricoPreco,
)
from gestao_orcamentos.services import reverter_importacao


# ==========================================
# COMANDO DE REVERSÃO DE IMPORTAÇÕES
# SISTEMA DE GESTÃO
# ==========================================

class Command(BaseCommand):

    help = (
        "Analisa uma importação de preços. "
        "Com --aplicar, permite confirmar a reversão "
        "com backup e nova validação dos conflitos."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "importacao_id",
            type=int,
            help="ID da importação que será analisada.",
        )

        parser.add_argument(
            "--aplicar",
            action="store_true",
            help="Permite confirmar a reversão real.",
        )

    def handle(self, *args, **options):
        importacao_id = options["importacao_id"]
        aplicar = options["aplicar"]

        # ==================================
        # LOCALIZA A IMPORTAÇÃO
        # ==================================

        try:
            importacao = ImportacaoPreco.objects.get(
                pk=importacao_id
            )
        except ImportacaoPreco.DoesNotExist as erro:
            raise CommandError(
                "Importação não encontrada."
            ) from erro

        if importacao.status != "CONCLUIDA":
            raise CommandError(
                "Somente importações concluídas "
                "podem ser revertidas."
            )

        itens = list(
            ItemImportacaoPreco.objects
            .filter(importacao=importacao)
            .select_related("material")
            .order_by("material_id")
        )

        if not itens:
            raise CommandError(
                "Esta importação não possui itens."
            )

        # ==================================
        # ANÁLISE DOS ITENS
        # ==================================

        novos = 0
        alterados = 0
        iguais = 0
        conflitos = []

        for item in itens:
            material = item.material
            identificacao = str(material)

            # Classifica todos os itens da importação.
            if item.criado_na_importacao:
                novos += 1
            elif item.preco_anterior != item.preco_novo:
                alterados += 1
            else:
                iguais += 1

            # Valida a consistência do preço anterior.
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

            # Verifica o preço atual.
            if material.preco_atual != item.preco_novo:
                conflitos.append(
                    f"{identificacao}: o preço atual "
                    "não corresponde ao preço importado."
                )

            # Ignora o histórico da própria importação.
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
                    f"{identificacao}: foram encontradas "
                    "alterações no histórico após a importação."
                )

            # Outra importação pode ter utilizado o material
            # sem mudar seu preço.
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

        # ==================================
        # RESULTADO DA ANÁLISE
        # ==================================

        self.stdout.write("\n--- ANÁLISE DE REVERSÃO ---")
        self.stdout.write(f"Importação: {importacao.id}")
        self.stdout.write(f"Arquivo: {importacao.nome_arquivo}")
        self.stdout.write(f"Materiais novos: {novos}")
        self.stdout.write(f"Preços alterados: {alterados}")
        self.stdout.write(f"Preços sem alteração: {iguais}")
        self.stdout.write(
            f"Conflitos encontrados: {len(conflitos)}"
        )

        if conflitos:
            self.stdout.write(
                self.style.ERROR("\nREVERSÃO BLOQUEADA.")
            )

            for conflito in conflitos:
                self.stdout.write(
                    self.style.ERROR(conflito)
                )

            if aplicar:
                raise CommandError(
                    "A reversão não foi executada "
                    "porque existem conflitos."
                )

            return

        self.stdout.write(
            self.style.SUCCESS(
                "\nAnálise concluída. "
                "Nenhum conflito de preço detectado "
                "pelas verificações atuais."
            )
        )

        # ==================================
        # MODO SOMENTE ANÁLISE
        # ==================================

        if not aplicar:
            self.stdout.write(
                self.style.WARNING(
                    "Nenhum preço foi alterado. "
                    "A reversão ainda não foi executada."
                )
            )
            return

        # ==================================
        # CONFIRMAÇÃO EXPLÍCITA
        # ==================================

        self.stdout.write(
            self.style.WARNING(
                "\nATENÇÃO: os preços anteriores serão "
                "restaurados e os materiais criados por "
                "esta importação serão desativados."
            )
        )

        confirmacao = f"REVERTER {importacao.id}"

        try:
            resposta = input(
                f"Digite {confirmacao} para continuar: "
            ).strip()
        except EOFError as erro:
            raise CommandError(
                "Não foi possível ler a confirmação. "
                "Nenhum dado foi alterado."
            ) from erro

        if resposta != confirmacao:
            self.stdout.write(
                "Reversão cancelada. Nenhum dado foi alterado."
            )
            return

        # ==================================
        # BACKUP ANTES DAS GRAVAÇÕES
        # ==================================

        backup = criar_backup()

        self.stdout.write(
            self.style.SUCCESS(
                f"Backup criado: {backup}"
            )
        )

        # ==================================
        # REVERSÃO E REGISTRO DO BACKUP
        # ==================================

        try:
            with transaction.atomic():
                # A função verifica novamente os conflitos.
                # Não depende apenas da análise anterior.
                resultado = reverter_importacao(
                    importacao_id=importacao.id
                )

                importacao_revertida = (
                    ImportacaoPreco.objects
                    .select_for_update()
                    .get(pk=importacao.id)
                )

                registro_backup = (
                    f"Backup anterior à reversão: {backup}."
                )

                importacao_revertida.observacoes = "\n".join(
                    texto
                    for texto in (
                        importacao_revertida.observacoes,
                        registro_backup,
                    )
                    if texto
                )

                # Preserva backup_arquivo, que guarda
                # o backup original da importação.
                importacao_revertida.save(
                    update_fields=["observacoes"]
                )

        except ValidationError as erro:
            detalhes = "; ".join(erro.messages)

            raise CommandError(
                "Reversão não concluída. "
                "As gravações desta tentativa foram desfeitas. "
                f"Backup preservado em: {backup}. "
                f"Motivo: {detalhes}"
            ) from erro

        except Exception as erro:
            raise CommandError(
                "Reversão não concluída. "
                "As gravações desta tentativa foram desfeitas. "
                f"Backup preservado em: {backup}. "
                f"Erro: {erro}"
            ) from erro

        # ==================================
        # RESULTADO FINAL
        # ==================================

        self.stdout.write(
            self.style.SUCCESS(
                "\nReversão concluída com sucesso!"
            )
        )

        self.stdout.write(
            f"Importação: {resultado['importacao_id']}"
        )
        self.stdout.write(
            f"Preços restaurados: {resultado['restaurados']}"
        )
        self.stdout.write(
            f"Materiais desativados: {resultado['desativados']}"
        )
        self.stdout.write(
            f"Preços sem alteração: {resultado['sem_alteracao']}"
        )