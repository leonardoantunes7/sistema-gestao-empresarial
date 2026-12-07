from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

# ==========================================
# FUNÇÕES DE VALIDAÇÃO
# ==========================================


def somente_numeros(valor):
    return "".join(numero for numero in valor if numero.isdigit())


def validar_cpf_cnpj(valor):
    if not valor:
        return

    documento = somente_numeros(valor)

    if len(documento) == 11:
        if documento == documento[0] * 11:
            raise ValidationError("CPF inválido.")

        numeros = [int(n) for n in documento]

        soma = sum(numeros[i] * (10 - i) for i in range(9))
        digito1 = (soma * 10 % 11) % 10

        soma = sum(numeros[i] * (11 - i) for i in range(10))
        digito2 = (soma * 10 % 11) % 10

        if numeros[9] != digito1 or numeros[10] != digito2:
            raise ValidationError("CPF inválido.")

    elif len(documento) == 14:
        if documento == documento[0] * 14:
            raise ValidationError("CNPJ inválido.")

        numeros = [int(n) for n in documento]

        pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]

        soma = sum(n * p for n, p in zip(numeros[:12], pesos1))
        resto = soma % 11
        digito1 = 0 if resto < 2 else 11 - resto

        pesos2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]

        soma = sum(n * p for n, p in zip(numeros[:13], pesos2))
        resto = soma % 11
        digito2 = 0 if resto < 2 else 11 - resto

        if numeros[12] != digito1 or numeros[13] != digito2:
            raise ValidationError("CNPJ inválido.")

    else:
        raise ValidationError("Informe um CPF ou CNPJ válido.")


def validar_telefone(valor):
    numeros = somente_numeros(valor)

    if len(numeros) not in (10, 11):
        raise ValidationError("Telefone inválido. Informe DDD e número.")


def validar_cep(valor):
    if not valor:
        return

    numeros = somente_numeros(valor)

    if len(numeros) != 8:
        raise ValidationError("CEP inválido. Informe 8 números.")


# ==========================================
# PRODUTOS
# ==========================================


class Produto(models.Model):

    TIPO_PRODUTO = [
        ("PRONTO", "Produto pronto"),
        ("SOB_MEDIDA", "Produto sob medida"),
    ]

    nome = models.CharField(max_length=100)

    tipo = models.CharField(max_length=20, choices=TIPO_PRODUTO)

    material = models.CharField(max_length=50)

    preco_metro = models.DecimalField(max_digits=10, decimal_places=2)

    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome


# ==========================================
# CLIENTES
# ==========================================


class Cliente(models.Model):

    nome = models.CharField(max_length=150)

    telefone = models.CharField(max_length=20, validators=[validar_telefone])

    cpf_cnpj = models.CharField(
        max_length=20, blank=True, default="", validators=[validar_cpf_cnpj]
    )

    cep = models.CharField(
        max_length=9, blank=True, default="", validators=[validar_cep]
    )

    logradouro = models.CharField(max_length=150, blank=True, default="")

    bairro = models.CharField(max_length=100, blank=True, default="")

    cidade = models.CharField(max_length=100, blank=True, default="")

    estado = models.CharField(max_length=2, blank=True, default="")

    endereco = models.CharField(max_length=200, blank=True, default="")

    observacoes = models.TextField(blank=True, default="")

    data_cadastro = models.DateTimeField(auto_now_add=True)

    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome


# ==========================================
# FORNECEDORES
# ==========================================


class Fornecedor(models.Model):

    nome = models.CharField(max_length=150)

    nome_fantasia = models.CharField(max_length=150, blank=True, default="")

    cpf_cnpj = models.CharField(
        max_length=20, blank=True, default="", validators=[validar_cpf_cnpj]
    )

    telefone = models.CharField(max_length=20, validators=[validar_telefone])

    email = models.EmailField(max_length=254, blank=True, default="")

    cep = models.CharField(
        max_length=9, blank=True, default="", validators=[validar_cep]
    )

    logradouro = models.CharField(max_length=150, blank=True, default="")

    numero = models.CharField(max_length=20, blank=True, default="")

    complemento = models.CharField(max_length=100, blank=True, default="")

    bairro = models.CharField(max_length=100, blank=True, default="")

    cidade = models.CharField(max_length=100, blank=True, default="")

    estado = models.CharField(max_length=2, blank=True, default="")

    observacoes = models.TextField(blank=True, default="")

    data_cadastro = models.DateTimeField(auto_now_add=True)

    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome


# ==========================================
# TABELAS DE PREÇOS
# ==========================================


class TabelaPreco(models.Model):

    nome = models.CharField(max_length=100, unique=True)

    descricao = models.TextField(blank=True, default="")

    ativa = models.BooleanField(default=True)

    criada_em = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nome


# ==========================================
# MATERIAIS E PREÇOS
# ==========================================


class MaterialPreco(models.Model):

    @staticmethod
    def e_cond(nome):
        prefixo, _, _ = nome.strip().casefold().replace(".", " ").partition(" ")
        return prefixo == "cond"

    UNIDADES = [
        ("METRO", "Metro"),
        ("UNIDADE", "Unidade"),
    ]

    tabela = models.ForeignKey(
        TabelaPreco, on_delete=models.PROTECT, related_name="materiais"
    )

    nome = models.CharField(max_length=150)

    ct = models.CharField(max_length=20, blank=True, default="")

    unidade = models.CharField(max_length=10, choices=UNIDADES)

    preco_atual = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))]
    )

    somente_metragem = models.BooleanField("somar apenas a metragem", default=False)
    ativo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tabela", "nome", "ct"], name="material_preco_unico_por_tabela"
            )
        ]

    @property
    def permite_modo_metragem(self):
        return self.unidade == "METRO" and self.e_cond(self.nome)

    def __str__(self):
        if self.ct:
            return f"{self.nome} - CT {self.ct}"

        return self.nome


# ==========================================
# HISTÓRICO DE ALTERAÇÕES DE PREÇOS
# ==========================================


class HistoricoPreco(models.Model):

    material = models.ForeignKey(
        MaterialPreco, on_delete=models.PROTECT, related_name="historico"
    )

    # NOVO CAMPO:
    # Identifica a importação que originou
    # determinada alteração de preço.
    #
    # NULL indica que a origem não está
    # vinculada a uma importação.

    importacao = models.ForeignKey(
        "ImportacaoPreco",
        on_delete=models.PROTECT,
        related_name="historicos_precos",
        null=True,
        blank=True,
    )

    preco_anterior = models.DecimalField(max_digits=12, decimal_places=2)

    preco_novo = models.DecimalField(max_digits=12, decimal_places=2)

    alterado_em = models.DateTimeField(auto_now_add=True)

    alterado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        ordering = ["-alterado_em"]

    def __str__(self):
        return f"{self.material.nome}: " f"{self.preco_anterior} -> {self.preco_novo}"


# ==========================================
# CONTROLE DE IMPORTAÇÕES DE PREÇOS
# ==========================================


class ImportacaoPreco(models.Model):

    STATUS = [
        ("PENDENTE", "Pendente"),
        ("CONCLUIDA", "Concluída"),
        ("FALHOU", "Falhou"),
        ("REVERTIDA", "Revertida"),
    ]

    nome_arquivo = models.CharField(max_length=255)

    hash_arquivo = models.CharField(max_length=64, blank=True, default="")

    status = models.CharField(max_length=20, choices=STATUS, default="PENDENTE")

    quantidade_materiais = models.PositiveIntegerField(default=0)

    realizada_em = models.DateTimeField(auto_now_add=True)

    realizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    backup_arquivo = models.CharField(max_length=255, blank=True, default="")

    observacoes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-realizada_em"]

    def __str__(self):
        return f"{self.nome_arquivo} - " f"{self.get_status_display()}"


# ==========================================
# ITENS DE IMPORTAÇÃO - SISTEMA DE GESTÃO
# ==========================================


class ItemImportacaoPreco(models.Model):

    importacao = models.ForeignKey(
        ImportacaoPreco, on_delete=models.PROTECT, related_name="itens"
    )

    material = models.ForeignKey(
        MaterialPreco, on_delete=models.PROTECT, related_name="itens_importacao"
    )

    criado_na_importacao = models.BooleanField(default=False)

    preco_anterior = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )

    preco_novo = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["importacao", "material"], name="item_unico_por_importacao"
            )
        ]

    def __str__(self):
        return f"{self.importacao.nome_arquivo} - " f"{self.material.nome}"


# ==========================================
# ORÇAMENTOS E PEDIDOS
# Valores comerciais são preservados por documento.
# ==========================================


class Orcamento(models.Model):
    na_lixeira = models.BooleanField(default=False, db_index=True)
    STATUS = [
        ("RASCUNHO", "Rascunho"),
        ("EMITIDO", "Emitido"),
        ("APROVADO", "Aprovado"),
        ("REJEITADO", "Rejeitado"),
        ("CANCELADO", "Cancelado"),
    ]
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name="orcamentos"
    )
    cliente_nome = models.CharField(max_length=150)
    cliente_documento = models.CharField(max_length=20, blank=True, default="")
    cliente_telefone = models.CharField(max_length=20, blank=True, default="")
    cliente_endereco = models.TextField(blank=True, default="")
    status = models.CharField(max_length=12, choices=STATUS, default="RASCUNHO")
    validade = models.DateField()
    observacoes = models.TextField(blank=True, default="")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    desconto = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    desconto_percentual = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
    )
    frete = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    versao = models.PositiveIntegerField(default=1)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orcamentos_criados",
    )

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    subtotal__gte=0, desconto__gte=0, frete__gte=0, total__gte=0
                ),
                name="orcamento_valores_nao_negativos",
            ),
            models.CheckConstraint(
                condition=models.Q(desconto__lte=models.F("subtotal")),
                name="orcamento_desconto_limite",
            ),
        ]

    def __str__(self):
        return f'ORC-{self.pk or "novo"}'


class ItemOrcamento(models.Model):
    somente_metragem = models.BooleanField(default=False)
    orcamento = models.ForeignKey(
        Orcamento, on_delete=models.CASCADE, related_name="itens"
    )
    material = models.ForeignKey(MaterialPreco, on_delete=models.PROTECT)
    descricao = models.CharField(max_length=200)
    unidade = models.CharField(max_length=10, choices=MaterialPreco.UNIDADES)
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    preco_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    preco_fixo = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    quantidade__gt=0, preco_unitario__gte=0, total__gte=0
                ),
                name="item_orcamento_valores_validos",
            )
        ]


class Pedido(models.Model):
    na_lixeira = models.BooleanField(default=False, db_index=True)
    STATUS = [
        ("ABERTO", "Aberto"),
        ("EM_PRODUCAO", "Em produção"),
        ("PRONTO", "Pronto para entrega"),
        ("ENTREGUE", "Entregue"),
        ("CANCELADO", "Cancelado"),
    ]
    orcamento = models.OneToOneField(
        Orcamento, on_delete=models.PROTECT, related_name="pedido"
    )
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name="pedidos"
    )
    cliente_nome = models.CharField(max_length=150)
    cliente_documento = models.CharField(max_length=20, blank=True, default="")
    cliente_telefone = models.CharField(max_length=20, blank=True, default="")
    cliente_endereco = models.TextField(blank=True, default="")
    status = models.CharField(max_length=12, choices=STATUS, default="ABERTO")
    previsao_entrega = models.DateField(null=True, blank=True)
    observacoes = models.TextField(blank=True, default="")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    desconto = models.DecimalField(max_digits=14, decimal_places=2)
    frete = models.DecimalField(max_digits=14, decimal_places=2)
    total = models.DecimalField(max_digits=14, decimal_places=2)
    versao = models.PositiveIntegerField(default=1)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pedidos_criados",
    )

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    subtotal__gte=0, desconto__gte=0, frete__gte=0, total__gte=0
                ),
                name="pedido_valores_nao_negativos",
            )
        ]

    def __str__(self):
        return f'PED-{self.pk or "novo"}'


class ItemPedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="itens")
    material = models.ForeignKey(MaterialPreco, on_delete=models.PROTECT)
    descricao = models.CharField(max_length=200)
    unidade = models.CharField(max_length=10, choices=MaterialPreco.UNIDADES)
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    preco_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    preco_fixo = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    quantidade__gt=0, preco_unitario__gte=0, total__gte=0
                ),
                name="item_pedido_valores_validos",
            )
        ]


class EventoComercial(models.Model):
    orcamento = models.ForeignKey(
        Orcamento, on_delete=models.PROTECT, related_name="eventos"
    )
    pedido = models.ForeignKey(
        Pedido, on_delete=models.PROTECT, null=True, blank=True, related_name="eventos"
    )
    descricao = models.CharField(max_length=255)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


class OrdemProducao(models.Model):
    pedido = models.OneToOneField(
        Pedido, on_delete=models.PROTECT, related_name="ordem_producao"
    )
    instrucoes = models.TextField("instruções de produção", blank=True)
    criado_em = models.DateTimeField("criada em", auto_now_add=True)
    na_lixeira = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-pk"]
        verbose_name = "ordem de produção"
        verbose_name_plural = "ordens de produção"

    def __str__(self):
        return f"OP-{self.pk} · {self.pedido}"


class PecaEstoque(models.Model):
    TIPOS = [("BOBINA", "Bobina"), ("SOBRA", "Sobra"), ("PRODUTO", "Produto")]

    identificacao = models.CharField("identificação", max_length=80, unique=True)
    tipo = models.CharField(max_length=7, choices=TIPOS)
    material = models.ForeignKey(MaterialPreco, on_delete=models.PROTECT)
    unidade = models.CharField(
        "medida no estoque", max_length=10, choices=[("METRO", "Metros"), ("UNIDADE", "Peças")],
        blank=True, default="",
    )
    localizacao = models.CharField("localização", max_length=120, blank=True)
    na_lixeira = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["identificacao"]
        verbose_name = "peça de estoque"
        verbose_name_plural = "peças de estoque"

    def __str__(self):
        return self.identificacao

    @property
    def unidade_estoque(self):
        return self.unidade or self.material.unidade

    @property
    def sigla_unidade(self):
        return "un." if self.unidade_estoque == "UNIDADE" else "m"

    def saldo(self):
        return self.movimentos.filter(na_lixeira=False).aggregate(
            saldo=models.Sum(MovimentoEstoque.variacao(), default=0)
        )["saldo"].quantize(Decimal("0.001"))


class MovimentoEstoque(models.Model):
    TIPOS = [("ENTRADA", "Entrada"), ("SAIDA", "Saída")]

    peca = models.ForeignKey(
        PecaEstoque, on_delete=models.PROTECT, related_name="movimentos"
    )
    pedido = models.ForeignKey(
        Pedido, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimentos_estoque"
    )
    automatico = models.BooleanField(default=False)
    tipo = models.CharField(max_length=7, choices=TIPOS)
    quantidade = models.DecimalField(
        "quantidade", max_digits=12, decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    observacao = models.CharField("observação", max_length=200, blank=True)
    criado_em = models.DateTimeField("registrado em", auto_now_add=True)
    na_lixeira = models.BooleanField(default=False, db_index=True)

    @staticmethod
    def variacao(prefixo=""):
        quantidade = models.F(f"{prefixo}quantidade")
        return models.Case(
            models.When(**{f"{prefixo}tipo": "ENTRADA"}, then=quantidade),
            default=-quantidade,
        )

    class Meta:
        ordering = ["-pk"]
        verbose_name = "movimentação de estoque"
        verbose_name_plural = "movimentações de estoque"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantidade__gt=0),
                name="estoque_quantidade_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} #{self.pk} · {self.peca}"


class Pagamento(models.Model):
    FORMAS = [
        ("PIX", "Pix"), ("DINHEIRO", "Dinheiro"),
        ("DEBITO", "Cartão de débito"), ("CREDITO", "Cartão de crédito"),
    ]

    pedido = models.ForeignKey(Pedido, on_delete=models.PROTECT, related_name="pagamentos")
    forma = models.CharField("forma de pagamento", max_length=8, choices=FORMAS)
    valor = models.DecimalField(
        max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))],
    )
    recebido_em = models.DateField("data do recebimento")
    observacao = models.CharField("observação", max_length=200, blank=True)
    na_lixeira = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-recebido_em", "-pk"]
        verbose_name = "recebimento"
        verbose_name_plural = "recebimentos"
        constraints = [
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="pagamento_valor_positivo"),
        ]

    def __str__(self):
        return f"Recebimento #{self.pk} · {self.pedido}"




class Despesa(models.Model):
    na_lixeira = models.BooleanField(default=False, db_index=True)
    descricao = models.CharField("descrição", max_length=200)
    data = models.DateField("data da despesa")
    valor = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        ordering = ["-data", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="despesa_valor_positivo"),
        ]

    def __str__(self):
        return self.descricao


class RelatorioFinanceiro(models.Model):
    na_lixeira = models.BooleanField(default=False, db_index=True)
    nome = models.CharField(max_length=120)
    inicio = models.DateField("data inicial")
    fim = models.DateField("data final")

    class Meta:
        ordering = ["-fim", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(fim__gte=models.F("inicio")),
                name="relatorio_financeiro_periodo_valido",
            ),
        ]

    def clean(self):
        super().clean()
        if self.inicio and self.fim and self.fim < self.inicio:
            raise ValidationError({"fim": "A data final deve ser igual ou posterior à inicial."})

    def __str__(self):
        return self.nome


class ContaFornecedor(models.Model):
    fornecedor = models.ForeignKey(Fornecedor, on_delete=models.PROTECT, related_name="contas_a_pagar")
    descricao = models.CharField("descrição", max_length=200)
    vencimento = models.DateField()
    valor = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        ordering = ["vencimento", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="conta_fornecedor_valor_positivo"),
        ]

    def __str__(self):
        return self.descricao


class PagamentoFornecedor(models.Model):
    conta = models.ForeignKey(ContaFornecedor, on_delete=models.PROTECT, related_name="pagamentos")
    valor = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    pago_em = models.DateField("data do pagamento")
    observacao = models.CharField("observação", max_length=200, blank=True)

    class Meta:
        ordering = ["-pago_em", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="pagamento_fornecedor_valor_positivo"),
        ]
