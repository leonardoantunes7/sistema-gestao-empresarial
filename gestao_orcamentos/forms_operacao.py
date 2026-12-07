from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Despesa, MaterialPreco, MovimentoEstoque, OrdemProducao, Pagamento, PecaEstoque, Pedido, RelatorioFinanceiro


class OrdemForm(forms.ModelForm):
    class Meta:
        model = OrdemProducao
        fields = ["pedido", "instrucoes"]
        widgets = {"instrucoes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pedido"].queryset = Pedido.objects.filter(
            na_lixeira=False, ordem_producao__isnull=True
        ).exclude(status__in=["CANCELADO", "ENTREGUE"])


class QuantidadeEstoqueField(forms.DecimalField):
    def __init__(self, **kwargs):
        super().__init__(min_value=0, max_digits=12, decimal_places=3, localize=True, **kwargs)


class PecaForm(forms.ModelForm):
    quantidade_inicial = QuantidadeEstoqueField(
        label="Quantidade inicial na loja",
        required=False,
        help_text="Informe o total na medida escolhida. Peças exigem número inteiro.",
    )

    class Meta:
        model = PecaEstoque
        fields = ["identificacao", "tipo", "material", "unidade", "localizacao"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["material"].queryset = MaterialPreco.objects.filter(
            ativo=True, tabela__ativa=True
        )
        self.fields["unidade"].choices = [
            ("", "Usar a medida do material"), *PecaEstoque._meta.get_field("unidade").choices,
        ]

    def clean(self):
        dados = super().clean()
        material = dados.get("material")
        unidade = dados.get("unidade") or (material.unidade if material else "")
        if "unidade" not in self.errors:
            dados["unidade"] = unidade
        if unidade == "UNIDADE" and dados.get("tipo") in ("BOBINA", "SOBRA"):
            self.add_error("unidade", "Bobinas e sobras são registradas em metros.")
        quantidade = dados.get("quantidade_inicial")
        if (
            unidade == "UNIDADE"
            and quantidade is not None and quantidade != quantidade.to_integral_value()
        ):
            self.add_error("quantidade_inicial", "Produtos por unidade exigem quantidade inteira.")
        return dados


class ContagemEstoqueForm(forms.Form):
    quantidade = QuantidadeEstoqueField(label="Quantidade contada na loja")
    saldo_anterior = forms.DecimalField(widget=forms.HiddenInput, localize=True)


class MovimentoForm(forms.ModelForm):
    class Meta:
        model = MovimentoEstoque
        fields = ["tipo", "quantidade", "observacao"]
        localized_fields = ["quantidade"]


class PagamentoForm(forms.ModelForm):
    class Meta:
        model = Pagamento
        fields = ["forma", "valor", "recebido_em", "observacao"]
        localized_fields = ["valor"]
        widgets = {
            "recebido_em": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("recebido_em", timezone.localdate())

    def clean_recebido_em(self):
        data = self.cleaned_data["recebido_em"]
        if data > timezone.localdate():
            raise forms.ValidationError("Informe a data de um recebimento já realizado.")
        return data


class CadastroMaterialForm(forms.ModelForm):
    class Meta:
        model = MaterialPreco
        fields = ["tabela", "nome", "ct", "somente_metragem", "preco_atual"]
        labels = {"ct": "CT", "preco_atual": "Preço em R$"}
        localized_fields = ["preco_atual"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tabela"].queryset = self.fields["tabela"].queryset.filter(ativa=True)
        if self.instance.pk:
            for campo in ("tabela", "nome", "ct"):
                self.fields[campo].disabled = True
            self.fields["preco_atual"].label = "Preço por metro (R$)" if self.instance.unidade == "METRO" else "Preço por unidade (R$)"
        self.fields["preco_atual"].required = False
        self.fields["preco_atual"].help_text = "Informe o preço por metro para COND ou por unidade para os demais."
        self.fields["somente_metragem"].help_text = "Opção para COND sem preço fixo."

    def clean(self):
        dados = super().clean()
        nome = dados.get("nome", "")
        if not nome:
            return dados
        unidade = self.instance.unidade if self.instance.pk else (
            "METRO" if dados.get("ct") or MaterialPreco.e_cond(nome) else "UNIDADE"
        )
        self.instance.unidade = unidade
        if dados.get("somente_metragem"):
            if unidade != "METRO" or not MaterialPreco.e_cond(nome):
                self.add_error("somente_metragem", "Escolha esta opção apenas para produtos COND.")
            if dados.get("preco_atual") is None and "preco_atual" not in self.errors:
                dados["preco_atual"] = self.instance.preco_atual if self.instance.pk else Decimal("0.00")
        elif dados.get("preco_atual") is None and "preco_atual" not in self.errors:
            self.add_error("preco_atual", "Informe o preço fixo.")
        return dados


class DespesaForm(forms.ModelForm):
    class Meta:
        model = Despesa
        fields = ["descricao", "data", "valor"]
        localized_fields = ["valor"]
        widgets = {"data": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["data"].initial = timezone.localdate


class RelatorioFinanceiroForm(forms.ModelForm):
    class Meta:
        model = RelatorioFinanceiro
        fields = ["nome", "inicio", "fim"]
        widgets = {
            "inicio": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "fim": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }
