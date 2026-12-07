from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .forms_operacao import DespesaForm, RelatorioFinanceiroForm
from .models import Despesa, Pagamento, RelatorioFinanceiro
from .views_operacao import lixeira_acao

TEMPLATES = "gestao_orcamentos/operacao/"


@login_required(login_url="/")
@require_http_methods(["GET", "POST"])
def despesa_editar(request, pk):
    despesas = Despesa.objects.filter(pk=pk, na_lixeira=False)
    despesa = get_object_or_404(despesas)
    form = DespesaForm(request.POST if request.method == "POST" else None, instance=despesa)
    if request.method == "POST" and form.is_valid():
        if not despesas.update(**form.cleaned_data):
            raise Http404
        messages.success(request, "Despesa atualizada.")
        return redirect("despesas")
    return render(request, TEMPLATES + "financeiro_form.html", {
        "titulo": "Editar despesa", "form": form, "voltar": "despesas",
    })


@login_required(login_url="/")
@require_http_methods(["GET", "POST"])
def relatorios(request):
    form = RelatorioFinanceiroForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        relatorio = form.save()
        messages.success(request, "Relatório salvo.")
        return redirect("relatorio_financeiro", pk=relatorio.pk)

    ativos = RelatorioFinanceiro.objects.filter(na_lixeira=False)
    pagina = Paginator(ativos, 25).get_page(request.GET.get("pagina"))
    return render(request, TEMPLATES + "relatorios_financeiros.html", {"form": form, "pagina": pagina})


@login_required(login_url="/")
def relatorio_detalhe(request, pk):
    relatorio = get_object_or_404(RelatorioFinanceiro, pk=pk, na_lixeira=False)
    periodo = (relatorio.inicio, relatorio.fim)
    recebido = Pagamento.objects.filter(
        na_lixeira=False, recebido_em__range=periodo,
    ).aggregate(total=Sum("valor", default=0))["total"]
    despesas = Despesa.objects.filter(
        na_lixeira=False, data__range=periodo,
    ).aggregate(total=Sum("valor", default=0))["total"]
    return render(request, TEMPLATES + "relatorio_financeiro.html", {
        "relatorio": relatorio, "recebido": recebido, "despesas": despesas,
        "resultado": recebido - despesas,
    })


@login_required(login_url="/")
@require_http_methods(["GET", "POST"])
def relatorio_editar(request, pk):
    relatorios_ativos = RelatorioFinanceiro.objects.filter(pk=pk, na_lixeira=False)
    relatorio = get_object_or_404(relatorios_ativos)
    form = RelatorioFinanceiroForm(request.POST if request.method == "POST" else None, instance=relatorio)
    if request.method == "POST" and form.is_valid():
        if not relatorios_ativos.update(**form.cleaned_data):
            raise Http404
        messages.success(request, "Relatório atualizado.")
        return redirect("relatorio_financeiro", pk=pk)
    return render(request, TEMPLATES + "financeiro_form.html", {
        "titulo": "Editar relatório financeiro", "form": form, "voltar": "relatorios_financeiros",
    })


@login_required(login_url="/")
@require_http_methods(["GET", "POST"])
def despesa_excluir(request, pk):
    if request.method == "POST":
        return lixeira_acao(request, "despesas", pk, "excluir")
    despesa = get_object_or_404(Despesa, pk=pk, na_lixeira=False)
    return render(request, TEMPLATES + "financeiro_excluir.html", {
        "titulo": "Enviar despesa à Lixeira", "objeto": despesa, "voltar": "despesas",
        "aviso": "A despesa sai dos cálculos dos relatórios até ser restaurada.",
    })


@login_required(login_url="/")
@require_http_methods(["GET", "POST"])
def relatorio_excluir(request, pk):
    if request.method == "POST":
        return lixeira_acao(request, "relatorios_financeiros", pk, "excluir")
    relatorio = get_object_or_404(RelatorioFinanceiro, pk=pk, na_lixeira=False)
    return render(request, TEMPLATES + "financeiro_excluir.html", {
        "titulo": "Enviar relatório à Lixeira", "objeto": relatorio, "voltar": "relatorios_financeiros",
        "aviso": "Você poderá restaurar o relatório com o mesmo nome e período.",
    })
