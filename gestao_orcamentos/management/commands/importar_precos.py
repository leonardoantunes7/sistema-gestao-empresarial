import csv
import hashlib
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import F

from gestao_orcamentos.models import (
    TabelaPreco,
    MaterialPreco,
    ImportacaoPreco,
    ItemImportacaoPreco,
)
from gestao_orcamentos.services import atualizar_preco

NOME_TABELA = "Tabela Principal"


# ==========================================
# CONVERSÃO DE PREÇOS
# ==========================================


def converter_preco(valor):
    valor = valor.strip().replace("R$", "").replace(" ", "")

    if not valor:
        raise ValueError("Preço vazio.")

    try:
        preco = Decimal(valor.replace(".", "").replace(",", "."))

    except InvalidOperation as erro:
        raise ValueError(f"Preço inválido: {valor}") from erro

    if not preco.is_finite() or preco < 0:
        raise ValueError(f"Preço inválido: {valor}")

    if preco.as_tuple().exponent < -2:
        raise ValueError(f"Preço com mais de duas casas: {valor}")

    if preco >= Decimal("10000000000"):
        raise ValueError("Preço excede o limite permitido.")

    return preco


# ==========================================
# LEITURA E VALIDAÇÃO DO CSV
# ==========================================


def ler_precos(caminho):
    with caminho.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as arquivo:
        linhas = list(csv.reader(arquivo, delimiter=";"))

    if len(linhas) < 2:
        raise CommandError("CSV vazio ou sem dados.")

    cabecalho = [campo.strip() for campo in linhas[0]]

    if len(cabecalho) < 4:
        raise CommandError("Cabeçalho incompleto.")

    if cabecalho[-2:] != ["Produto", "Preço"]:
        raise CommandError("As duas últimas colunas devem ser Produto e Preço.")

    materiais = cabecalho[1:-2]

    if any(not nome for nome in materiais):
        raise CommandError("Material sem nome no cabeçalho.")

    if len({nome.casefold() for nome in materiais}) != len(materiais):
        raise CommandError("Materiais duplicados no cabeçalho.")

    registros = []
    chaves = set()
    erros = []

    for numero, linha in enumerate(
        linhas[1:],
        start=2,
    ):
        if len(linha) != len(cabecalho):
            erros.append(f"Linha {numero}: colunas incorretas.")
            continue

        # Mantém o CT como texto, inclusive "1,2".
        ct = linha[0].strip()

        # ==================================
        # CHAPAS: PREÇO POR METRO
        # ==================================

        for indice, material in enumerate(
            materiais,
            start=1,
        ):
            valor = linha[indice].strip()

            if not valor:
                continue

            if not ct:
                erros.append(f"Linha {numero}: {material} sem CT.")
                continue

            try:
                preco = converter_preco(valor)

            except ValueError as erro:
                erros.append(f"Linha {numero}: {erro}")
                continue

            chave = (
                material.casefold(),
                ct,
            )

            if chave in chaves:
                erros.append(f"Linha {numero}: material e CT duplicados.")
                continue

            chaves.add(chave)

            registros.append(
                {
                    "nome": material,
                    "ct": ct,
                    "unidade": "METRO",
                    "preco": preco,
                }
            )

        # ==================================
        # PRODUTOS DAS ÚLTIMAS COLUNAS
        # ==================================

        nome = linha[-2].strip()
        valor = linha[-1].strip()

        if nome or valor:
            if not nome or not valor:
                erros.append(f"Linha {numero}: produto incompleto.")
                continue

            try:
                preco = converter_preco(valor)

            except ValueError as erro:
                erros.append(f"Linha {numero}: {erro}")
                continue

            chave = (
                nome.casefold(),
                "",
            )

            if chave in chaves:
                erros.append(f"Linha {numero}: produto duplicado.")
                continue

            chaves.add(chave)

            unidade = "METRO" if MaterialPreco.e_cond(nome) else "UNIDADE"

            registros.append(
                {
                    "nome": nome,
                    "ct": "",
                    "unidade": unidade,
                    "preco": preco,
                }
            )

    if erros:
        raise CommandError("\n".join(erros))

    if not registros:
        raise CommandError("Nenhum preço encontrado.")

    return materiais, registros


# ==========================================
# BACKUP SEGURO DO SQLITE
# ==========================================


def criar_backup():
    if connection.vendor != "sqlite":
        raise CommandError("Backup automático disponível apenas para SQLite.")

    # Evita executar backup na conexão com uma
    # transação aberta, o que pode causar espera.
    if connection.in_atomic_block or not connection.get_autocommit():
        raise CommandError(
            "O backup deve ser executado fora " "de uma transação aberta."
        )

    nome_banco = connection.settings_dict["NAME"]

    if (
        not nome_banco
        or str(nome_banco) == ":memory:"
        or str(nome_banco).startswith("file:memory")
    ):
        raise CommandError("O backup exige um banco SQLite salvo em arquivo.")

    origem = Path(nome_banco)

    if not origem.is_file():
        raise CommandError("Banco SQLite não encontrado.")

    pasta = Path(settings.BASE_DIR) / "backups_precos"

    pasta.mkdir(
        parents=True,
        exist_ok=True,
    )

    data = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    destino = pasta / f"backup_precos_{data}.sqlite3"

    try:
        connection.ensure_connection()

        with sqlite3.connect(str(destino)) as copia:
            connection.connection.backup(copia)

            resultado = copia.execute("PRAGMA integrity_check").fetchall()

            if resultado != [("ok",)]:
                raise RuntimeError("Backup não passou na verificação.")

    except Exception as erro:
        destino.unlink(missing_ok=True)

        raise CommandError(f"Não foi possível criar o backup: {erro}") from erro

    return destino


# ==========================================
# COMANDO DE IMPORTAÇÃO
# ==========================================


class Command(BaseCommand):

    help = "Simula ou importa preços com backup " "e histórico individual dos itens."

    def add_arguments(self, parser):
        parser.add_argument(
            "--aplicar",
            action="store_true",
            help="Permite confirmar a importação real.",
        )

    def handle(self, *args, **options):
        caminho = Path(settings.BASE_DIR) / "dados_importacao" / "precos_originais.csv"

        if not caminho.is_file():
            raise CommandError(f"Arquivo não encontrado: {caminho}")

        # Calcula o hash antes e depois da leitura
        # para detectar alterações durante a análise.
        hash_arquivo = hashlib.sha256(caminho.read_bytes()).hexdigest()

        materiais, registros = ler_precos(caminho)

        hash_apos_leitura = hashlib.sha256(caminho.read_bytes()).hexdigest()

        if hash_apos_leitura != hash_arquivo:
            raise CommandError(
                "O arquivo CSV foi alterado durante " "a leitura. Tente novamente."
            )

        # CT preenchido identifica registros de chapas.
        # Produtos COND são por metro, mas não são
        # contados aqui como combinações de chapa e CT.
        chapas = sum(1 for registro in registros if registro["ct"])

        produtos = len(registros) - chapas

        itens_por_metro = sum(
            1 for registro in registros if registro["unidade"] == "METRO"
        )

        itens_por_unidade = sum(
            1 for registro in registros if registro["unidade"] == "UNIDADE"
        )

        self.stdout.write("\n--- RESUMO ---")
        self.stdout.write(f"Tabela: {NOME_TABELA}")
        self.stdout.write(f"Tipos de materiais: {len(materiais)}")
        self.stdout.write(f"Preços de chapas: {chapas}")
        self.stdout.write(f"Produtos avulsos: {produtos}")
        self.stdout.write(f"Itens por metro: {itens_por_metro}")
        self.stdout.write(f"Itens por unidade: {itens_por_unidade}")
        self.stdout.write(f"Total: {len(registros)}")

        if ImportacaoPreco.objects.filter(
            hash_arquivo=hash_arquivo,
            status="CONCLUIDA",
        ).exists():
            raise CommandError("Este arquivo já possui importação concluída.")

        tabela = TabelaPreco.objects.filter(nome=NOME_TABELA).first()

        if tabela is not None and not tabela.ativa:
            raise CommandError("A tabela de destino está inativa.")

        existentes = {}

        if tabela is not None:
            existentes = {
                (material.nome, material.ct): material
                for material in MaterialPreco.objects.filter(tabela=tabela)
            }

        novos = 0
        alterados = 0
        iguais = 0

        # Guarda o estado exibido na simulação.
        estado_anterior = {}

        for registro in registros:
            chave = (
                registro["nome"],
                registro["ct"],
            )

            atual = existentes.get(chave)

            if atual is None:
                estado_anterior[chave] = None
                novos += 1
                continue

            if atual.unidade != registro["unidade"]:
                raise CommandError("Unidade incompatível: " f"{registro['nome']}")

            if not atual.ativo:
                raise CommandError(f"{atual}: o cadastro está inativo.")

            estado_anterior[chave] = (
                atual.pk,
                atual.preco_atual,
                atual.unidade,
                atual.ativo,
            )

            if atual.preco_atual != registro["preco"]:
                alterados += 1
            else:
                iguais += 1

        tabela_id_anterior = tabela.pk if tabela is not None else None

        self.stdout.write("\n--- ALTERAÇÕES PREVISTAS ---")
        self.stdout.write(f"Novos: {novos}")
        self.stdout.write(f"Alterados: {alterados}")
        self.stdout.write(f"Sem alteração: {iguais}")

        # ==================================
        # MODO SIMULAÇÃO
        # ==================================

        if not options["aplicar"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "\nSimulação concluída. " "Nenhum dado foi importado."
                )
            )
            return

        # ==================================
        # CONFIRMAÇÃO EXPLÍCITA
        # ==================================

        self.stdout.write(
            self.style.WARNING("\nATENÇÃO: os preços serão gravados no banco.")
        )

        resposta = input("Digite CONFIRMAR para continuar: ").strip()

        if resposta != "CONFIRMAR":
            self.stdout.write("Importação cancelada.")
            return

        hash_atual = hashlib.sha256(caminho.read_bytes()).hexdigest()

        if hash_atual != hash_arquivo:
            raise CommandError(
                "O arquivo CSV foi alterado durante "
                "a operação. Importação cancelada."
            )

        # Backup fora da transação de gravação.
        backup = criar_backup()

        self.stdout.write(self.style.SUCCESS(f"Backup criado: {backup}"))

        # ==================================
        # GRAVAÇÃO EM TRANSAÇÃO
        # ==================================

        try:
            with transaction.atomic():
                # Em SQLite, obtém a reserva de escrita
                # antes das consultas de revalidação.
                if connection.vendor == "sqlite":
                    TabelaPreco.objects.filter(nome=NOME_TABELA).update(
                        ativa=F("ativa")
                    )

                if ImportacaoPreco.objects.filter(
                    hash_arquivo=hash_arquivo,
                    status="CONCLUIDA",
                ).exists():
                    raise ValueError("Arquivo já importado.")

                tabela = (
                    TabelaPreco.objects.select_for_update()
                    .filter(nome=NOME_TABELA)
                    .first()
                )

                tabela_id_atual = tabela.pk if tabela is not None else None

                if tabela_id_atual != tabela_id_anterior:
                    raise ValueError(
                        "A tabela mudou desde a análise. " "Execute uma nova simulação."
                    )

                if tabela is not None and not tabela.ativa:
                    raise ValueError("A tabela de destino está inativa.")

                atuais = {}

                if tabela is not None:
                    atuais = {
                        (material.nome, material.ct): material
                        for material in (
                            MaterialPreco.objects.select_for_update()
                            .filter(tabela=tabela)
                            .order_by("pk")
                        )
                    }

                # Confere se os dados continuam iguais
                # aos apresentados antes da confirmação.
                for registro in registros:
                    chave = (
                        registro["nome"],
                        registro["ct"],
                    )

                    material = atuais.get(chave)

                    estado_atual = (
                        (
                            material.pk,
                            material.preco_atual,
                            material.unidade,
                            material.ativo,
                        )
                        if material is not None
                        else None
                    )

                    if estado_atual != estado_anterior[chave]:
                        raise ValueError(
                            "O cadastro ou preço mudou desde "
                            f"a análise: {registro['nome']}. "
                            "Execute uma nova simulação."
                        )

                if tabela is None:
                    tabela = TabelaPreco.objects.create(nome=NOME_TABELA)

                importacao = ImportacaoPreco.objects.create(
                    nome_arquivo=caminho.name,
                    hash_arquivo=hash_arquivo,
                    status="PENDENTE",
                    quantidade_materiais=len(registros),
                    backup_arquivo=str(backup),
                    observacoes=(
                        f"Tabela: {NOME_TABELA}. "
                        f"Novos: {novos}. "
                        f"Alterados: {alterados}. "
                        f"Iguais: {iguais}."
                    ),
                )

                # ==================================
                # MATERIAIS E HISTÓRICO
                # ==================================

                for registro in registros:
                    chave = (
                        registro["nome"],
                        registro["ct"],
                    )

                    material = atuais.get(chave)

                    criado_na_importacao = False
                    preco_anterior = None

                    if material is None:
                        material = MaterialPreco(
                            tabela=tabela,
                            nome=registro["nome"],
                            ct=registro["ct"],
                            unidade=registro["unidade"],
                            preco_atual=registro["preco"],
                        )

                        material.full_clean()
                        material.save()

                        atuais[chave] = material
                        criado_na_importacao = True

                    else:
                        if material.unidade != registro["unidade"]:
                            raise ValueError("Unidade alterada: " f"{material.nome}")

                        if not material.ativo:
                            raise ValueError(f"{material}: o cadastro está inativo.")

                        preco_anterior = material.preco_atual

                        if preco_anterior != registro["preco"]:
                            atualizar_preco(
                                material.id,
                                registro["preco"],
                                importacao=importacao,
                            )

                    ItemImportacaoPreco.objects.create(
                        importacao=importacao,
                        material=material,
                        criado_na_importacao=criado_na_importacao,
                        preco_anterior=preco_anterior,
                        preco_novo=registro["preco"],
                    )

                importacao.status = "CONCLUIDA"

                importacao.save(update_fields=["status"])

        except Exception as erro:
            raise CommandError(
                "Importação não concluída. "
                "As gravações da transação foram revertidas. "
                f"Backup preservado em: {backup}. "
                f"Erro: {erro}"
            ) from erro

        self.stdout.write(self.style.SUCCESS("\nImportação concluída com sucesso!"))
        self.stdout.write(f"Itens registrados: {len(registros)}")
