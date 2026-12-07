import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import SimpleTestCase


class TesteBackupSQLite(SimpleTestCase):
    def test_copia_e_restaura_sem_substituir_origem_ou_destino(self):
        with TemporaryDirectory() as temp:
            pasta = Path(temp)
            fonte = pasta / "banco original.sqlite3"
            backup = pasta / "backups" / "copia.sqlite3"
            restaurado = pasta / "restaurado.sqlite3"

            with closing(sqlite3.connect(fonte)) as banco:
                banco.executescript(
                    "CREATE TABLE django_migrations (nome TEXT);"
                    "CREATE TABLE registros (nome TEXT);"
                    "INSERT INTO registros VALUES ('Pedido de teste');"
                )

            saida = StringIO()
            banco_padrao = connections["default"]
            with patch.dict(banco_padrao.settings_dict, {"NAME": fonte}):
                call_command("banco_sqlite", "backup", str(backup), stdout=saida)
            call_command("banco_sqlite", "restaurar", str(backup), str(restaurado), stdout=saida)

            for arquivo in (fonte, backup, restaurado):
                with closing(sqlite3.connect(arquivo)) as banco:
                    self.assertEqual(banco.execute("SELECT nome FROM registros").fetchone(),
                                     ("Pedido de teste",))
            with self.assertRaisesMessage(CommandError, "Já existe um arquivo nesse destino"):
                call_command("banco_sqlite", "restaurar", str(backup), str(fonte), stdout=saida)

    def test_remove_copia_invalida(self):
        with TemporaryDirectory() as temp:
            pasta = Path(temp)
            invalido = pasta / "invalido.sqlite3"
            invalido.write_text("Arquivo sem banco válido", encoding="utf-8")
            destino = pasta / "copia.sqlite3"

            with self.assertRaises(CommandError):
                call_command("banco_sqlite", "restaurar", str(invalido), str(destino))
            self.assertFalse(destino.exists())
