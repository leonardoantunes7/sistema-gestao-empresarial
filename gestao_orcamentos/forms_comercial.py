from datetime import timedelta
from decimal import Decimal
from django import forms
from django.forms import formset_factory
from django.utils import timezone, translation
from .models import Cliente, MaterialPreco


class DecimalBRField(forms.DecimalField):
    def to_python(self, value):
        with translation.override("pt-br"):
            return super().to_python(value)


class MaterialSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        material = getattr(value, "instance", None)
        if material is not None:
            option["attrs"]["data-preco"] = f"{material.preco_atual:.2f}"
            option["attrs"]["data-unidade"] = material.unidade
            if material.permite_modo_metragem:
                option["attrs"]["data-cond"] = "true"
            if material.unidade == "METRO" and material.somente_metragem:
                option["attrs"]["data-so-metragem"] = "true"
        return option


class MaterialChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        preco = "Só metragem" if obj.somente_metragem else f"R$ {obj.preco_atual:.2f}"
        return f"{obj.tabela.nome} | {obj} | {obj.get_unidade_display()} | {preco}"


class OrcamentoForm(forms.Form):
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.filter(ativo=True).order_by("nome")
    )
    validade = forms.DateField(
        label="Válido até",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    desconto_percentual = DecimalBRField(
        label="Desconto (%)",
        required=False,
        max_value=100,
        max_digits=5,
        decimal_places=2,
        min_value=0,
        initial=0,
        localize=True,
    )
    frete = DecimalBRField(
        label="Frete em R$ (opcional)",
        required=False,
        max_digits=14,
        decimal_places=2,
        min_value=0,
        initial=0,
        localize=True,
    )
    observacoes = forms.CharField(
        label="Observações",
        required=False,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    versao = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and not self.initial.get("validade"):
            self.initial["validade"] = timezone.localdate() + timedelta(days=7)

    def clean_desconto_percentual(self):
        if "desconto_percentual" not in self.data and self.data.get("desconto"):
            raise forms.ValidationError("Reabra a tela e informe o desconto em porcentagem.")
        return self.cleaned_data["desconto_percentual"]

    def clean_frete(self):
        return self.cleaned_data["frete"] or Decimal("0.00")

    def clean_validade(self):
        valor = self.cleaned_data["validade"]
        if valor < timezone.localdate():
            raise forms.ValidationError("A validade não pode estar no passado.")
        return valor


class ItemComercialForm(forms.Form):
    material = MaterialChoiceField(
        queryset=MaterialPreco.objects.filter(ativo=True, tabela__ativa=True)
        .select_related("tabela")
        .order_by("nome", "ct"),
        widget=MaterialSelect,
    )
    modo_preco = forms.ChoiceField(
        label="Cobrança do COND",
        choices=[
            ("", "Usar cadastro"),
            ("METRO", "Só por metro"),
            ("PECA_METRO", "Preço fixo da peça + por metro"),
            ("MEDIDA", "Só metragem (sem cobrança)"),
            ("FIXO", "Preço por metro do cadastro"),
        ],
        required=False,
    )
    trechos = forms.CharField(
        label="Trechos em metros",
        required=False,
        max_length=500,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: 1,20 + 2,30", "aria-label": "Trechos em metros"}),
    )
    quantidade = DecimalBRField(
        required=False,
        max_digits=12,
        decimal_places=3,
        min_value=Decimal("0.001"),
        localize=True,
        initial=1,
    )
    preco_unitario = DecimalBRField(
        label="Preço unitário em R$",
        required=False,
        max_digits=12,
        decimal_places=2,
        min_value=0,
        localize=True,
        help_text="Em branco: usa o preço atual da tabela ao salvar.",
        widget=forms.TextInput(attrs={"aria-label": "Preço unitário ou valor por metro em reais"}),
    )

    def clean(self):
        dados = super().clean()
        material, quantidade = dados.get("material"), dados.get("quantidade")
        if dados.get("modo_preco") and material and not material.permite_modo_metragem:
            self.add_error("modo_preco", "Escolha como cobrar apenas em produtos COND por metro.")
        if dados.get("modo_preco") in ("METRO", "PECA_METRO"):
            if dados.get("preco_unitario") is None and "preco_unitario" not in self.errors:
                self.add_error("preco_unitario", "Informe o valor por metro.")
        trechos = dados.get("trechos")
        if material and trechos:
            if material.unidade != "METRO":
                self.add_error("trechos", "Trechos são usados apenas em itens vendidos por metro.")
            else:
                try:
                    campo = self.fields["quantidade"]
                    quantidade = sum(campo.clean(trecho.strip() or "0") for trecho in trechos.split("+"))
                    quantidade = campo.clean(quantidade)
                    dados["quantidade"] = quantidade
                except forms.ValidationError as erro:
                    self.add_error("trechos", erro)
        elif quantidade is None and "quantidade" not in self.errors:
            self.add_error("quantidade", "Informe uma quantidade ou os trechos em metros.")
        if (
            material
            and quantidade
            and material.unidade == "UNIDADE"
            and quantidade != quantidade.to_integral_value()
        ):
            self.add_error(
                "quantidade", "Produtos por unidade exigem quantidade inteira."
            )
        return dados


ItensFormSet = formset_factory(
    ItemComercialForm,
    extra=1,
    min_num=1,
    validate_min=True,
    max_num=100,
    validate_max=True,
    absolute_max=100,
    can_delete=True,
)


class PedidoDadosForm(forms.Form):
    previsao_entrega = forms.DateField(
        label="Previsão de entrega",
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    observacoes = forms.CharField(
        label="Observações",
        required=False,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    versao = forms.IntegerField(widget=forms.HiddenInput, min_value=1)
