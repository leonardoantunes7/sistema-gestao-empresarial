from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Exists, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from .models import ItemOrcamento, Orcamento, Pedido
from .forms_comercial import OrcamentoForm, ItensFormSet, PedidoDadosForm
from .services_comercial import (
    salvar_orcamento,
    mudar_orcamento,
    converter_em_pedido,
    alterar_pedido,
)


def _erro(request, erro):
    texto = (
        " ".join(erro.messages)
        if isinstance(erro, ValidationError)
        else "O banco está ocupado. Reabra a página e tente novamente."
    )
    messages.error(request, texto)


@login_required(login_url="/")
def orcamentos(request):
    busca = request.GET.get("busca", "").strip()
    status = request.GET.get("status", "")
    lista = Orcamento.objects.filter(na_lixeira=False).annotate(
        tem_metragem_sem_preco=Exists(
            ItemOrcamento.objects.filter(orcamento_id=OuterRef("pk"), somente_metragem=True)
        )
    )
    if busca:
        filtro = Q(cliente_nome__icontains=busca)
        if busca.isdigit():
            filtro |= Q(pk=int(busca))
        lista = lista.filter(filtro)
    if status in dict(Orcamento.STATUS):
        lista = lista.filter(status=status)
    return render(
        request,
        "gestao_orcamentos/comercial/lista.html",
        {
            "pagina": Paginator(lista, 20).get_page(request.GET.get("page")),
            "busca": busca,
            "status": status,
            "situacoes": Orcamento.STATUS,
            "tipo": "orcamentos",
        },
    )


@login_required(login_url="/")
def orcamento_form(request, pk=None):
    objeto = get_object_or_404(Orcamento, pk=pk) if pk else None
    if objeto and objeto.na_lixeira:
        return redirect("orcamento_detalhe", pk=objeto.pk)
    if objeto and objeto.status != "RASCUNHO":
        messages.error(request, "Somente rascunhos podem ser editados.")
        return redirect("orcamento_detalhe", pk=objeto.pk)
    inicial, linhas = {}, []
    if objeto:
        inicial = {
            "cliente": objeto.cliente_id,
            "validade": objeto.validade,
            "desconto_percentual": objeto.desconto_percentual,
            "frete": objeto.frete,
            "observacoes": objeto.observacoes,
            "versao": objeto.versao,
        }
        linhas = [
            {
                "material": i.material_id,
                "quantidade": i.quantidade,
                "preco_unitario": None if i.somente_metragem else i.preco_unitario,
                "modo_preco": (
                    "PECA_METRO" if i.preco_fixo is not None else
                    "MEDIDA" if i.somente_metragem and i.material.permite_modo_metragem else
                    "METRO" if i.material.permite_modo_metragem else ""
                ),
            }
            for i in objeto.itens.select_related("material")
        ]
    dados = request.POST if request.method == "POST" else None
    form = OrcamentoForm(dados, initial=inicial)
    if objeto and objeto.desconto_percentual is None and objeto.desconto:
        form.fields["desconto_percentual"].help_text = (
            "Este rascunho tem desconto em reais. Deixe em branco para mantê-lo "
            "ou informe uma porcentagem para recalcular. Use 0 para retirar o desconto."
        )
    formset = ItensFormSet(dados, initial=linhas, prefix="itens")
    if request.method == "POST":
        valido = form.is_valid()
        valido_itens = formset.is_valid()
        if valido and valido_itens:
            try:
                salvo = salvar_orcamento(
                    form.cleaned_data,
                    [f.cleaned_data for f in formset],
                    request.user,
                    pk,
                )
                messages.success(
                    request, "Orçamento salvo. Confira os valores antes de emitir."
                )
                if not salvo.frete:
                    messages.warning(request, "Orçamento sem frete. Confira antes de emitir.")
                return redirect("orcamento_detalhe", pk=salvo.pk)
            except (ValidationError, DatabaseError) as erro:
                form.add_error(
                    None,
                    (
                        " ".join(erro.messages)
                        if isinstance(erro, ValidationError)
                        else "O banco está ocupado. Reabra a página e tente novamente."
                    ),
                )
    return render(
        request,
        "gestao_orcamentos/comercial/form.html",
        {"form": form, "formset": formset, "objeto": objeto},
    )


@login_required(login_url="/")
def orcamento_detalhe(request, pk):
    objeto = get_object_or_404(Orcamento, pk=pk)
    pedido = Pedido.objects.filter(orcamento=objeto).first()
    return render(
        request,
        "gestao_orcamentos/comercial/detalhe.html",
        {
            "objeto": objeto,
            "pedido": pedido,
            "itens": objeto.itens.all(),
            "tem_metragem_sem_preco": objeto.itens.filter(somente_metragem=True).exists(),
            "tem_itens_com_preco": objeto.itens.filter(somente_metragem=False).exists(),
            "eventos": objeto.eventos.select_related("usuario")[:30],
            "tipo": "orcamento",
            "desconto_percentual": objeto.desconto_percentual,
        },
    )


@login_required(login_url="/")
@require_POST
def orcamento_acao(request, pk):
    get_object_or_404(Orcamento, pk=pk)
    try:
        versao = int(request.POST.get("versao", ""))
    except (ValueError, TypeError):
        messages.error(request, "Versão inválida. Reabra a página.")
        return redirect("orcamento_detalhe", pk=pk)
    try:
        if request.POST.get("acao") == "converter":
            pedido = converter_em_pedido(pk, versao, request.user)
            messages.success(
                request, "Pedido disponível. Os valores aprovados foram preservados."
            )
            baixados = pedido.movimentos_estoque.filter(
                tipo="SAIDA", peca__material_id=OuterRef("material_id")
            ).filter(
                Q(peca__unidade=OuterRef("unidade"))
                | Q(peca__unidade="", peca__material__unidade=OuterRef("unidade"))
            )
            if pedido.status == "ABERTO" and pedido.itens.filter(~Exists(baixados)).exists():
                messages.info(request, "Itens sem saldo cadastrado na unidade do pedido não tiveram baixa no estoque.")
            return redirect("pedido_detalhe", pk=pedido.pk)
        mudar_orcamento(pk, request.POST.get("acao"), versao, request.user)
        messages.success(request, "Situação do orçamento atualizada.")
    except (ValidationError, DatabaseError) as erro:
        _erro(request, erro)
    return redirect("orcamento_detalhe", pk=pk)


@login_required(login_url="/")
def pedidos(request):
    busca = request.GET.get("busca", "").strip()
    status = request.GET.get("status", "")
    lista = Pedido.objects.filter(na_lixeira=False)
    if busca:
        filtro = Q(cliente_nome__icontains=busca)
        if busca.isdigit():
            filtro |= Q(pk=int(busca))
        lista = lista.filter(filtro)
    if status in dict(Pedido.STATUS):
        lista = lista.filter(status=status)
    return render(
        request,
        "gestao_orcamentos/comercial/lista.html",
        {
            "pagina": Paginator(lista, 20).get_page(request.GET.get("page")),
            "busca": busca,
            "status": status,
            "situacoes": Pedido.STATUS,
            "tipo": "pedidos",
        },
    )


@login_required(login_url="/")
def pedido_detalhe(request, pk):
    objeto = get_object_or_404(Pedido, pk=pk)
    form = PedidoDadosForm(
        initial={
            "previsao_entrega": objeto.previsao_entrega,
            "observacoes": objeto.observacoes,
            "versao": objeto.versao,
        }
    )
    return render(
        request,
        "gestao_orcamentos/comercial/detalhe.html",
        {
            "objeto": objeto,
            "form": form,
            "itens": objeto.itens.all(),
            "eventos": objeto.eventos.select_related("usuario")[:30],
            "tipo": "pedido",
            "desconto_percentual": objeto.orcamento.desconto_percentual,
        },
    )


@login_required(login_url="/")
@require_POST
def pedido_acao(request, pk):
    objeto = get_object_or_404(Pedido, pk=pk)
    acao = request.POST.get("acao")
    if acao not in ["salvar", "EM_PRODUCAO", "PRONTO", "ENTREGUE", "CANCELADO"]:
        messages.error(request, "Ação inválida. Nenhuma alteração foi realizada.")
        return redirect("pedido_detalhe", pk=pk)
    form = PedidoDadosForm(request.POST)
    try:
        if acao == "salvar":
            if not form.is_valid():
                return render(
                    request,
                    "gestao_orcamentos/comercial/detalhe.html",
                    {
                        "objeto": objeto,
                        "form": form,
                        "itens": objeto.itens.all(),
                        "eventos": objeto.eventos.select_related("usuario")[:30],
                        "tipo": "pedido",
                    },
                )
            alterar_pedido(pk, form.cleaned_data, request.user)
        else:
            try:
                versao = int(request.POST.get("versao", ""))
            except (ValueError, TypeError) as erro:
                raise ValidationError("Versão inválida. Reabra a página.") from erro
            alterar_pedido(pk, {"versao": versao}, request.user, destino=acao)
        messages.success(request, "Pedido atualizado.")
    except (ValidationError, DatabaseError) as erro:
        _erro(request, erro)
    return redirect("pedido_detalhe", pk=pk)
