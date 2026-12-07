from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import ContaFornecedor, Fornecedor, PagamentoFornecedor

TEMPLATES = "gestao_orcamentos/operacao/"


class ContaForm(forms.ModelForm):
    fornecedor = forms.ModelChoiceField(queryset=Fornecedor.objects.filter(ativo=True).order_by("nome"))

    class Meta:
        model = ContaFornecedor
        fields = ["fornecedor", "descricao", "vencimento", "valor"]
        localized_fields = ["valor"]
        widgets = {"vencimento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class PagamentoFornecedorForm(forms.ModelForm):
    class Meta:
        model = PagamentoFornecedor
        fields = ["valor", "pago_em", "observacao"]
        localized_fields = ["valor"]
        widgets = {"pago_em": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def clean_pago_em(self):
        data = self.cleaned_data["pago_em"]
        if data > timezone.localdate():
            raise forms.ValidationError("Informe a data de um pagamento já realizado.")
        return data


@login_required(login_url="/")
def contas(request):
    form = ContaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            conta = form.save()
            messages.success(request, "Conta registrada.")
            return redirect("conta_fornecedor", pk=conta.pk)
        except DatabaseError:
            form.add_error(None, "Não foi possível salvar a conta. Tente novamente.")
    lista = (
        ContaFornecedor.objects.select_related("fornecedor")
        .annotate(pago=Sum("pagamentos__valor", default=Decimal("0.00")))
        .order_by("vencimento", "pk")
    )
    fornecedor_id = request.GET.get("fornecedor", "")
    if fornecedor_id.isascii() and fornecedor_id.isdigit() and len(fornecedor_id) <= 18:
        lista = lista.filter(fornecedor_id=int(fornecedor_id))
    return render(request, TEMPLATES + "contas_fornecedores.html", {
        "form": form, "pagina": Paginator(lista, 25).get_page(request.GET.get("pagina")),
        "hoje": timezone.localdate(), "fornecedores": Fornecedor.objects.order_by("nome"),
        "fornecedor_id": fornecedor_id,
    })


@login_required(login_url="/")
def detalhe(request, pk):
    conta = get_object_or_404(ContaFornecedor.objects.select_related("fornecedor"), pk=pk)
    form = PagamentoFornecedorForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                conta = get_object_or_404(ContaFornecedor.objects.select_for_update(), pk=pk)
                total_pago = conta.pagamentos.aggregate(total=Sum("valor", default=Decimal("0.00")))["total"]
                if form.cleaned_data["valor"] > conta.valor - total_pago:
                    form.add_error("valor", "O pagamento ultrapassa o saldo da conta.")
                else:
                    pagamento = form.save(commit=False)
                    pagamento.conta = conta
                    pagamento.save()
                    messages.success(request, "Pagamento registrado.")
                    return redirect("conta_fornecedor", pk=pk)
        except DatabaseError:
            form.add_error(None, "Não foi possível registrar o pagamento. Tente novamente.")
    pago = conta.pagamentos.aggregate(total=Sum("valor", default=Decimal("0.00")))["total"]
    return render(request, TEMPLATES + "conta_fornecedor.html", {
        "conta": conta, "form": form, "pago": pago, "saldo": conta.valor - pago,
    })
