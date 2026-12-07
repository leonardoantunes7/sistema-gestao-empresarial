from django.core.management.base import BaseCommand
from django.db import transaction
from gestao_orcamentos.models import Cliente, Fornecedor, TabelaPreco, MaterialPreco

class Command(BaseCommand):
    help = "Cria registros fictícios para demonstração local."

    @transaction.atomic
    def handle(self, *args, **options):
        Cliente.objects.get_or_create(nome="Cliente Demonstração", defaults={"telefone": "11900000000"})
        Fornecedor.objects.get_or_create(nome="Fornecedor Demonstração", defaults={"telefone": "11900000000", "email": "demo@example.invalid"})
        tabela, _ = TabelaPreco.objects.get_or_create(nome="Tabela demonstrativa")
        MaterialPreco.objects.get_or_create(tabela=tabela, nome="Material demonstrativo", ct="DEMO", defaults={"unidade": "UNIDADE", "preco_atual": "25.00"})
        self.stdout.write(self.style.SUCCESS("Dados fictícios criados."))
