import sqlite3
from contextlib import closing
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections


class Command(BaseCommand):
    help = "Cria ou restaura uma cópia verificada do banco SQLite em um arquivo novo."

    def add_arguments(self, parser):
        acoes = parser.add_subparsers(dest="acao", required=True)
        salvar = acoes.add_parser("backup", help="Copiar o banco configurado no Django.")
        salvar.add_argument("destino", type=Path)
        restaurar = acoes.add_parser("restaurar", help="Gerar um banco novo a partir de um backup.")
        restaurar.add_argument("origem", type=Path)
        restaurar.add_argument("destino", type=Path)

    def handle(self, *args, **opcoes):
        destino = opcoes["destino"].expanduser().resolve()
        banco = connections["default"]
        if opcoes["acao"] == "backup":
            if banco.vendor != "sqlite":
                raise CommandError("Este comando é destinado a bancos SQLite em arquivo.")
            origem = Path(banco.settings_dict["NAME"])
        else:
            origem = opcoes["origem"]
        origem = origem.expanduser().resolve()

        if not origem.is_file():
            raise CommandError(f"Arquivo de origem não encontrado: {origem}")
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            # Reserva um arquivo novo sem substituir um destino que já exista.
            with destino.open("xb"):
                pass
        except FileExistsError as erro:
            raise CommandError(f"Já existe um arquivo nesse destino: {destino}") from erro
        except OSError as erro:
            raise CommandError(f"Não foi possível preparar o destino: {erro}") from erro

        try:
            with closing(sqlite3.connect(f"{origem.as_uri()}?mode=ro", uri=True)) as fonte:
                with closing(sqlite3.connect(destino)) as copia:
                    fonte.backup(copia)
                    if copia.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise CommandError("A cópia falhou na verificação de integridade.")
                    if not copia.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'django_migrations'"
                    ).fetchone():
                        raise CommandError("O arquivo de origem não é um banco Django migrado.")
        except (sqlite3.Error, OSError, CommandError) as erro:
            destino.unlink(missing_ok=True)
            raise CommandError(f"Falha ao criar a cópia: {erro}") from erro

        self.stdout.write(self.style.SUCCESS(f"Cópia verificada: {destino}"))
