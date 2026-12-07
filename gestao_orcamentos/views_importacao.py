import base64
import binascii
import hashlib
import logging
import secrets
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction
from django.db.models import F
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .forms import ImportacaoPrecoForm
from .models import (
    ImportacaoPreco,
    ItemImportacaoPreco,
    MaterialPreco,
    TabelaPreco,
)
from .services import atualizar_preco
from .management.commands.importar_precos import (
    NOME_TABELA,
    ler_precos,
)


logger = logging.getLogger(__name__)

SALT = "gestao.confirmar_importacao.v1"
VALIDADE_SEGUNDOS = 1800
LIMITE_BYTES = 2 * 1024 * 1024


# ==========================================
# PREPARAÇÃO DA PRÉVIA
# NÃO ALTERA PREÇOS NEM CADASTRA MATERIAIS
# ==========================================

def preparar_previa(registros):
    tabela = TabelaPreco.objects.filter(
        nome=NOME_TABELA
    ).first()

    existentes = {}

    if tabela is not None:
        existentes = {
            (material.nome, material.ct): material
            for material in MaterialPreco.objects.filter(
                tabela=tabela
            )
        }

    itens = []
    conflitos = []

    resumo = {
        "novos": 0,
        "alterados": 0,
        "iguais": 0,
        "total": len(registros),
    }

    if tabela is not None and not tabela.ativa:
        conflitos.append(
            "A tabela de destino está inativa."
        )

    for registro in registros:
        chave = (
            registro["nome"],
            registro["ct"],
        )

        material = existentes.get(chave)

        preco_anterior = (
            material.preco_atual
            if material is not None
            else None
        )

        if material is None:
            acao = "NOVO"
            descricao = "Cadastrar material"
            resumo["novos"] += 1

        elif material.unidade != registro["unidade"]:
            acao = "CONFLITO"
            descricao = "Unidade incompatível"

            conflitos.append(
                f"{material}: a unidade do CSV "
                "é diferente da unidade cadastrada."
            )

        elif not material.ativo:
            acao = "CONFLITO"
            descricao = "Material inativo"

            conflitos.append(
                f"{material}: o cadastro está inativo. "
                "A importação não deve reativá-lo "
                "automaticamente."
            )

        elif preco_anterior != registro["preco"]:
            acao = "ATUALIZAR"
            descricao = "Atualizar preço"
            resumo["alterados"] += 1

        else:
            acao = "IGUAL"
            descricao = "Manter preço"
            resumo["iguais"] += 1

        itens.append({
            "nome": registro["nome"],
            "ct": registro["ct"],
            "unidade": registro["unidade"],
            "preco_anterior": preco_anterior,
            "preco_novo": registro["preco"],
            "acao": acao,
            "descricao": descricao,
        })

    return {
        "itens": itens,
        "resumo": resumo,
        "conflitos": conflitos,
    }


# ==========================================
# ESTADO DOS CADASTROS E PREÇOS
# ==========================================

def _estado(registros, bloquear=False):
    tabelas = TabelaPreco.objects.filter(
        nome=NOME_TABELA
    )

    if bloquear:
        tabelas = tabelas.select_for_update()

    tabela = tabelas.first()

    materiais = (
        MaterialPreco.objects
        .filter(tabela=tabela)
        .order_by("pk")
    )

    if bloquear:
        materiais = materiais.select_for_update()

    atuais = {
        (material.nome, material.ct): material
        for material in materiais
    }

    estado = {
        "tabela": (
            [tabela.pk, tabela.ativa]
            if tabela is not None
            else None
        ),
        "materiais": [],
    }

    for registro in registros:
        material = atuais.get((
            registro["nome"],
            registro["ct"],
        ))

        estado["materiais"].append(
            [
                material.pk,
                str(material.preco_atual),
                material.unidade,
                material.ativo,
            ]
            if material is not None
            else None
        )

    return estado, tabela, atuais


# ==========================================
# LEITURA DO CONTEÚDO DO CSV
# ==========================================

def _ler_conteudo(conteudo):
    with TemporaryDirectory(
        prefix="gestao_previa_"
    ) as pasta:
        caminho = Path(pasta) / "precos.csv"

        caminho.write_bytes(conteudo)

        _, registros = ler_precos(caminho)

    if not registros:
        raise CommandError(
            "O CSV não contém preços para importar."
        )

    return registros


# ==========================================
# BACKUP VERIFICADO DO SQLITE
# ==========================================

def _backup_sqlite():
    if connection.vendor != "sqlite":
        raise CommandError(
            "Esta versão da confirmação exige banco SQLite."
        )

    nome = connection.settings_dict["NAME"]

    if (
        not nome
        or str(nome) == ":memory:"
        or str(nome).startswith("file:memory")
    ):
        raise CommandError(
            "O backup exige um banco SQLite salvo em arquivo."
        )

    origem = Path(nome).resolve()

    pasta = Path(settings.BASE_DIR) / "backups_precos"
    pasta.mkdir(
        parents=True,
        exist_ok=True,
    )

    destino = (
        pasta
        / f"backup_web_{uuid4().hex}.sqlite3"
    )

    try:
        # Uma conexão separada evita usar backup()
        # na conexão com transação de escrita aberta.
        with sqlite3.connect(
            origem.as_uri() + "?mode=ro",
            uri=True,
            timeout=10,
        ) as fonte:
            with sqlite3.connect(
                str(destino)
            ) as copia:
                fonte.backup(copia)

                resultado = copia.execute(
                    "PRAGMA integrity_check"
                ).fetchall()

                if resultado != [("ok",)]:
                    raise CommandError(
                        "O backup não passou na "
                        "verificação de integridade."
                    )

    except Exception:
        destino.unlink(missing_ok=True)
        raise

    return destino


# ==========================================
# CONFIRMAÇÃO E GRAVAÇÃO DA IMPORTAÇÃO
# ==========================================

def _confirmar(request):
    if request.POST.get("confirmacao") != "CONFIRMAR":
        raise CommandError(
            "Marque a confirmação antes de gravar os preços."
        )

    token = request.POST.get("token", "")

    if len(token) > 6 * LIMITE_BYTES:
        raise CommandError(
            "Prévia inválida. Analise novamente o CSV."
        )

    try:
        dados = signing.loads(
            token,
            salt=SALT,
            max_age=VALIDADE_SEGUNDOS,
        )

    except signing.SignatureExpired as erro:
        raise CommandError(
            "A prévia expirou após 30 minutos. "
            "Analise o CSV novamente."
        ) from erro

    except signing.BadSignature as erro:
        raise CommandError(
            "Prévia inválida. Analise novamente o CSV."
        ) from erro

    if (
        dados.get("usuario") != request.user.pk
        or dados.get("sessao")
        != request.session.get("importacao_nonce")
    ):
        raise CommandError(
            "A prévia não pertence a esta sessão. "
            "Analise o CSV novamente."
        )

    try:
        conteudo = base64.b64decode(
            dados["csv"],
            validate=True,
        )

    except (KeyError, ValueError, binascii.Error) as erro:
        raise CommandError(
            "Conteúdo da prévia inválido."
        ) from erro

    if len(conteudo) > LIMITE_BYTES:
        raise CommandError(
            "O arquivo deve ter no máximo 2 MB."
        )

    arquivo_hash = hashlib.sha256(
        conteudo
    ).hexdigest()

    registros = _ler_conteudo(conteudo)

    with transaction.atomic():
        # SQLite não aplica select_for_update().
        # O UPDATE obtém a reserva de escrita antes
        # das consultas que validam a confirmação.
        if connection.vendor == "sqlite":
            TabelaPreco.objects.filter(
                nome=NOME_TABELA
            ).update(
                ativa=F("ativa")
            )

        else:
            raise CommandError(
                "Esta versão da confirmação exige banco SQLite."
            )

        if ImportacaoPreco.objects.filter(
            hash_arquivo=arquivo_hash,
            status="CONCLUIDA",
        ).exists():
            raise CommandError(
                "Este arquivo já possui importação concluída. "
                "Nenhum preço foi alterado."
            )

        estado, tabela, atuais = _estado(
            registros,
            bloquear=True,
        )

        if estado != dados.get("estado"):
            raise CommandError(
                "Os cadastros ou preços mudaram desde a prévia. "
                "Analise novamente o CSV."
            )

        previa = preparar_previa(registros)

        if previa["conflitos"]:
            raise CommandError(
                " ".join(previa["conflitos"])
            )

        # Valida os materiais novos antes do backup
        # e antes de inserir os registros.
        for registro in registros:
            chave = (
                registro["nome"],
                registro["ct"],
            )

            if chave not in atuais:
                candidato = MaterialPreco(
                    tabela=tabela,
                    nome=registro["nome"],
                    ct=registro["ct"],
                    unidade=registro["unidade"],
                    preco_atual=registro["preco"],
                )

                candidato.full_clean(
                    exclude=(
                        ["tabela"]
                        if tabela is None
                        else None
                    )
                )

        backup = _backup_sqlite()

        if tabela is None:
            tabela = TabelaPreco.objects.create(
                nome=NOME_TABELA
            )

        resumo = previa["resumo"]

        importacao = ImportacaoPreco(
            nome_arquivo=dados["nome_arquivo"],
            hash_arquivo=arquivo_hash,
            status="PENDENTE",
            quantidade_materiais=len(registros),
            realizada_por=request.user,
            backup_arquivo=str(backup),
            observacoes=(
                f"Tabela: {NOME_TABELA}. "
                f"Novos: {resumo['novos']}. "
                f"Alterados: {resumo['alterados']}. "
                f"Iguais: {resumo['iguais']}."
            ),
        )

        importacao.full_clean()
        importacao.save()

        for registro in registros:
            chave = (
                registro["nome"],
                registro["ct"],
            )

            material = atuais.get(chave)

            criado = material is None

            preco_anterior = (
                None
                if criado
                else material.preco_atual
            )

            if criado:
                material = MaterialPreco(
                    tabela=tabela,
                    nome=registro["nome"],
                    ct=registro["ct"],
                    unidade=registro["unidade"],
                    preco_atual=registro["preco"],
                )

                material.full_clean()
                material.save()

            elif preco_anterior != registro["preco"]:
                atualizar_preco(
                    material.pk,
                    registro["preco"],
                    usuario=request.user,
                    importacao=importacao,
                )

            ItemImportacaoPreco.objects.create(
                importacao=importacao,
                material=material,
                criado_na_importacao=criado,
                preco_anterior=preco_anterior,
                preco_novo=registro["preco"],
            )

        importacao.status = "CONCLUIDA"

        importacao.save(
            update_fields=["status"]
        )

    return {
        "id": importacao.pk,
        "nome_arquivo": importacao.nome_arquivo,
        **resumo,
    }


# ==========================================
# ENVIO, PRÉVIA E CONFIRMAÇÃO PELO NAVEGADOR
# ==========================================

@login_required(login_url="/")
@require_http_methods(["GET", "POST"])
def importar_precos(request):
    confirmando = (
        request.method == "POST"
        and request.POST.get("acao") == "confirmar"
    )

    formulario = ImportacaoPrecoForm(
        (
            request.POST
            if request.method == "POST" and not confirmando
            else None
        ),
        (
            request.FILES
            if request.method == "POST" and not confirmando
            else None
        ),
    )

    contexto = {
        "form": formulario,
        "previa": None,
        "nome_tabela": NOME_TABELA,
        "resultado": request.session.pop(
            "importacao_resultado",
            None,
        ),
    }

    try:
        if confirmando:
            resultado = _confirmar(request)

            request.session[
                "importacao_resultado"
            ] = resultado

            return redirect("importar_precos")

        if request.method == "POST" and formulario.is_valid():
            arquivo = formulario.cleaned_data["arquivo"]

            limite = min(
                formulario.TAMANHO_MAXIMO,
                LIMITE_BYTES,
            )

            conteudo = bytearray()

            for bloco in arquivo.chunks():
                if len(conteudo) + len(bloco) > limite:
                    raise CommandError(
                        "O arquivo deve ter no máximo 2 MB."
                    )

                conteudo.extend(bloco)

            conteudo = bytes(conteudo)

            registros = _ler_conteudo(conteudo)

            arquivo_hash = hashlib.sha256(
                conteudo
            ).hexdigest()

            if ImportacaoPreco.objects.filter(
                hash_arquivo=arquivo_hash,
                status="CONCLUIDA",
            ).exists():
                raise CommandError(
                    "Este arquivo já possui importação concluída."
                )

            # Mantém as leituras da prévia e do estado
            # dentro da mesma transação.
            with transaction.atomic():
                estado, _, _ = _estado(registros)
                previa = preparar_previa(registros)

            nome = Path(
                arquivo.name.replace("\\", "/")
            ).name

            if not nome or len(nome) > 255:
                raise CommandError(
                    "O nome do arquivo deve ter "
                    "entre 1 e 255 caracteres."
                )

            previa["nome_arquivo"] = nome
            contexto["previa"] = previa

            if not previa["conflitos"]:
                nonce = request.session.get(
                    "importacao_nonce"
                )

                if not nonce:
                    nonce = secrets.token_urlsafe(32)

                    request.session[
                        "importacao_nonce"
                    ] = nonce

                contexto["token"] = signing.dumps(
                    {
                        "usuario": request.user.pk,
                        "sessao": nonce,
                        "nome_arquivo": nome,
                        "csv": base64.b64encode(
                            conteudo
                        ).decode("ascii"),
                        "estado": estado,
                    },
                    salt=SALT,
                    compress=True,
                )

    except UnicodeDecodeError:
        contexto["erro"] = (
            "Não foi possível ler o arquivo. "
            "Salve o CSV como UTF-8 e tente novamente."
        )

        if not confirmando:
            formulario.add_error(
                "arquivo",
                contexto["erro"],
            )

    except CommandError as erro:
        contexto["erro"] = str(erro)

        if not confirmando:
            formulario.add_error(
                "arquivo",
                str(erro),
            )

    except ValidationError as erro:
        contexto["erro"] = " ".join(
            erro.messages
        )

    except (OSError, sqlite3.Error, DatabaseError):
        logger.exception(
            "Falha no processamento da importação de preços"
        )

        contexto["erro"] = (
            "Não foi possível concluir a operação. "
            "Se houve tentativa de gravação, "
            "as alterações desta tentativa foram desfeitas. "
            "Analise o CSV novamente."
        )

    except Exception:
        logger.exception(
            "Erro inesperado na importação de preços"
        )

        contexto["erro"] = (
            "Ocorreu uma falha inesperada. "
            "As alterações da transação foram desfeitas. "
            "Confira o terminal antes de tentar novamente."
        )

    return render(
        request,
        "gestao_orcamentos/importar_precos.html",
        contexto,
    )