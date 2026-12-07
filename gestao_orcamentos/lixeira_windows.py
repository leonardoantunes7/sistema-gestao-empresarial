import os
import subprocess
import sys
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from django.core import serializers
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models.deletion import ProtectedError

from .models import EventoComercial, Orcamento, Pedido

# Execute a operação no contexto do usuário que abriu o servidor local.
ENVIAR_ARQUIVO_PARA_LIXEIRA = r"""
$ErrorActionPreference = 'Stop'
try {
    if (-not [Environment]::UserInteractive) { exit 1 }
    Add-Type -AssemblyName Microsoft.VisualBasic
    $arquivo = $env:GESTAO_ARQUIVO_LIXEIRA
    [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile(
        $arquivo,
        [Microsoft.VisualBasic.FileIO.UIOption]::OnlyErrorDialogs,
        [Microsoft.VisualBasic.FileIO.RecycleOption]::SendToRecycleBin,
        [Microsoft.VisualBasic.FileIO.UICancelOption]::ThrowException
    )
    $nome = [System.IO.Path]::GetFileNameWithoutExtension($arquivo)
    $lixeira = (New-Object -ComObject Shell.Application).NameSpace(10)
    foreach ($item in $lixeira.Items()) {
        if ([System.IO.Path]::GetFileNameWithoutExtension($item.Name) -eq $nome) {
            exit 0
        }
    }
    exit 1
} catch { exit 1 }
"""


def pode_excluir_permanentemente(usuario, modelo):
    meta = modelo._meta
    return usuario.has_perm(f"{meta.app_label}.delete_{meta.model_name}")


def windows_local(request):
    if sys.platform != "win32":
        return False
    try:
        origem_local = ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
    except ValueError:
        return False
    host = urlsplit("//" + request.get_host()).hostname
    return origem_local and host in {"localhost", "127.0.0.1", "::1"}


def _enviar_copia_para_lixeira(nome, dados):
    try:
        pasta_copias = Path(os.environ["LOCALAPPDATA"]) / "SistemaGestao" / "CopiasDaLixeira"
        pasta_copias.mkdir(parents=True, exist_ok=True)
        powershell = (
            Path(os.environ["SystemRoot"])
            / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        )
        arquivo = pasta_copias / nome
        with arquivo.open("x", encoding="utf-8") as destino:
            destino.write(dados)
        subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", ENVIAR_ARQUIVO_PARA_LIXEIRA],
            env={**os.environ, "GESTAO_ARQUIVO_LIXEIRA": str(arquivo)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=25,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (KeyError, OSError, subprocess.SubprocessError) as erro:
        raise ValidationError(
            "O Windows não confirmou a cópia na Lixeira. O registro continua no sistema."
        ) from erro


@transaction.atomic
def excluir_registro_arquivado(modelo, pk, campo, valor_excluido):
    registro = modelo.objects.select_for_update().filter(pk=pk, **{campo: valor_excluido}).first()
    if registro is None:
        raise ValidationError("O registro já foi excluído ou restaurado.")
    registros = [registro]
    try:
        if isinstance(registro, Orcamento):
            if Pedido.objects.filter(orcamento=registro).exists():
                raise ValidationError("Este orçamento está vinculado a um pedido.")
            registros.extend(registro.itens.all())
            registros.extend(registro.eventos.all())
            registro.eventos.all().delete()
        elif isinstance(registro, Pedido):
            if registro.status not in ("CANCELADO", "ENTREGUE") and registro.movimentos_estoque.exists():
                raise ValidationError("Restaure e cancele o pedido antes de excluir permanentemente.")
            registros.extend(registro.itens.all())
            eventos = EventoComercial.objects.filter(pedido=registro)
            registros.extend(eventos)
            eventos.update(pedido=None)

        # Guarde os valores originais antes que o Django limpe a chave primária.
        dados = serializers.serialize("json", registros, ensure_ascii=False, indent=2)
        registro.delete()
    except ProtectedError as erro:
        raise ValidationError(
            "O registro está vinculado a outros dados do sistema. Ele continua na lixeira."
        ) from erro

    nome = f"Sistema_Gestao_{modelo._meta.model_name}_{pk}_{uuid4().hex[:12]}.json"
    # Se a cópia não chegar à Lixeira do Windows, a transação retorna ao estado anterior.
    _enviar_copia_para_lixeira(nome, dados)
