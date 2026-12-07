from collections import defaultdict
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Sum
from django.http import Http404
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms_operacao import (
    CadastroMaterialForm, ContagemEstoqueForm, DespesaForm, MovimentoForm,
    OrdemForm, PagamentoForm, PecaForm,
)
from .lixeira_windows import excluir_registro_arquivado, pode_excluir_permanentemente, windows_local
from .models import Cliente, Despesa, MaterialPreco, MovimentoEstoque, OrdemProducao, PecaEstoque, Pedido, TabelaPreco
from .operacoes import TIPOS, alterar_lixeira, registrar_contagem_estoque, saldo_pago, validar_lancamento
from .views_comercial import _erro
from .services import atualizar_preco

TEMPLATES = "gestao_orcamentos/operacao/"


@login_required(login_url="/")
def lixeira(request):
    tipo = request.GET.get("tipo", "pedidos")
    if tipo not in TIPOS:
        raise Http404("Tipo de registro inválido.")
    modelo, titulo, campo, excluido, _ = TIPOS[tipo]
    registros = modelo.objects.filter(**{campo: excluido}).order_by("-pk")
    return render(request, TEMPLATES + "lixeira.html", {
        "opcoes": [(chave, dados[1]) for chave, dados in TIPOS.items()],
        "tipo": tipo,
        "titulo": titulo,
        "pagina": Paginator(registros, 25).get_page(request.GET.get("pagina")),
        "pode_excluir_permanentemente": pode_excluir_permanentemente(request.user, modelo),
        "windows_local": windows_local(request),
    })


def _vinculos_exclusao_pedido(usuario, pedido):
    vinculos = []
    for tipo in ("producao", "recebimentos"):
        modelo, titulo, campo, excluido, _ = TIPOS[tipo]
        pode_excluir = pode_excluir_permanentemente(usuario, modelo)
        for registro in modelo.objects.filter(pedido=pedido).order_by("pk"):
            na_lixeira = getattr(registro, campo) == excluido
            url = reverse(
                "lixeira_exclusao_permanente",
                kwargs={"tipo": tipo, "pk": registro.pk},
                query={"voltar": "pedido"},
            ) if na_lixeira and pode_excluir else ""
            vinculos.append({
                "registro": registro, "tipo": titulo, "url": url,
                "na_lixeira": na_lixeira, "pode_excluir": pode_excluir,
            })
    return vinculos


@login_required(login_url="/")
@never_cache
@require_http_methods(["GET", "POST"])
def lixeira_exclusao_permanente(request, tipo, pk):
    if tipo not in TIPOS:
        raise Http404("Tipo de registro inválido.")
    modelo, _, campo, excluido, _ = TIPOS[tipo]
    if not pode_excluir_permanentemente(request.user, modelo) or not windows_local(request):
        raise PermissionDenied
    registro = get_object_or_404(modelo, pk=pk, **{campo: excluido})
    retorno = reverse("lixeira", query={"tipo": tipo})
    if tipo in ("producao", "recebimentos") and request.GET.get("voltar") == "pedido":
        if registro.pedido.na_lixeira and pode_excluir_permanentemente(request.user, Pedido):
            retorno = reverse("lixeira_exclusao_permanente", kwargs={
                "tipo": "pedidos", "pk": registro.pedido_id,
            })
    vinculos = _vinculos_exclusao_pedido(request.user, registro) if tipo == "pedidos" else []
    if request.method == "POST":
        if vinculos:
            messages.error(request, "Confira abaixo os registros que precisam ser resolvidos primeiro.")
        elif request.POST.get("confirmar") != "sim":
            messages.error(request, "Confirme a exclusão para continuar.")
        else:
            try:
                excluir_registro_arquivado(modelo, pk, campo, excluido)
                messages.success(request, "Registro excluído do sistema. A cópia foi enviada à Lixeira do Windows.")
                return redirect(retorno)
            except (DatabaseError, ValidationError) as erro:
                _erro(request, erro)
                if tipo == "pedidos":
                    vinculos = _vinculos_exclusao_pedido(request.user, registro)
    return render(request, TEMPLATES + "confirmar_exclusao.html", {
        "registro": registro,
        "retorno": retorno,
        "vinculos": vinculos,
    })


@login_required(login_url="/")
@require_POST
def lixeira_acao(request, tipo, pk, acao):
    if tipo not in TIPOS or acao not in ("excluir", "restaurar"):
        raise Http404("Ação inválida.")
    modelo, _, _, _, retorno = TIPOS[tipo]
    restaurar = acao == "restaurar"
    objeto = None
    try:
        with transaction.atomic():
            objeto = get_object_or_404(modelo.objects.select_for_update(), pk=pk)
            if tipo == "movimentos":
                PecaEstoque.objects.select_for_update().get(pk=objeto.peca_id)
            alterado = alterar_lixeira(objeto, tipo, restaurar, request.user)
        if alterado:
            messages.success(request, "Registro restaurado." if restaurar else "Registro enviado à lixeira.")
    except (ValidationError, DatabaseError) as erro:
        _erro(request, erro)
    if restaurar:
        return redirect(reverse("lixeira", query={"tipo": tipo}))
    if tipo == "movimentos" and objeto:
        return redirect("estoque_detalhe", pk=objeto.peca_id)
    if tipo == "recebimentos" and objeto:
        return redirect("financeiro_detalhe", pk=objeto.pedido_id)
    if retorno == "cadastros_materiais":
        return redirect(reverse(retorno, query={"tipo": tipo}))
    return redirect(retorno)


@login_required(login_url="/")
def historico_cliente(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    return render(request, TEMPLATES + "historico.html", {
        "cliente": cliente,
        "pagina": Paginator(cliente.pedidos.all(), 25).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="/")
def producao(request):
    if request.method == "POST":
        try:
            with transaction.atomic():
                form = OrdemForm(request.POST)
                if form.is_valid():
                    form.save()
                    messages.success(request, "Ordem de produção criada.")
                    return redirect("producao")
        except DatabaseError as erro:
            _erro(request, erro)
            form = OrdemForm(request.POST)
    else:
        form = OrdemForm()
    ordens = OrdemProducao.objects.filter(na_lixeira=False).select_related("pedido")
    return render(request, TEMPLATES + "producao.html", {
        "form": form, "ordens": ordens,
    })


def _catalogo_estoque():
    pecas_do_material = PecaEstoque.objects.filter(material_id=OuterRef("pk"), na_lixeira=False)
    return MaterialPreco.objects.annotate(tem_estoque=Exists(pecas_do_material)).filter(
        Q(ativo=True, tabela__ativa=True) | Q(tem_estoque=True)
    )


@login_required(login_url="/")
def estoque(request):
    material_catalogo = request.GET.get("material", "")
    inicial_form = None
    if material_catalogo.isascii() and material_catalogo.isdigit() and len(material_catalogo) <= 18:
        material = MaterialPreco.objects.filter(
            pk=material_catalogo, ativo=True, tabela__ativa=True
        ).first()
        if material:
            inicial_form = {"material": material, "tipo": "PRODUTO"}
    form = PecaForm(request.POST if request.method == "POST" else None, initial=inicial_form)
    if request.method == "POST":
        try:
            with transaction.atomic():
                if form.is_valid():
                    peca = form.save()
                    inicial = form.cleaned_data["quantidade_inicial"]
                    if inicial:
                        registrar_contagem_estoque(peca, inicial)
                    messages.success(request, "Registro de estoque cadastrado.")
                    return redirect("estoque_detalhe", pk=peca.pk)
        except ValidationError as erro:
            form.add_error(None, erro)
        except DatabaseError as erro:
            _erro(request, erro)
    pecas = PecaEstoque.objects.filter(na_lixeira=False)
    pecas_do_material = pecas.filter(material_id=OuterRef("pk"))
    materiais = _catalogo_estoque()
    tabelas = TabelaPreco.objects.filter(pk__in=materiais.order_by().values("tabela_id")).order_by("nome")
    busca = request.GET.get("busca", "").strip()
    tipo = request.GET.get("tipo", "")
    tabela = request.GET.get("tabela", "")
    foco = request.GET.get("foco", "")
    if foco.isascii() and foco.isdigit() and len(foco) <= 18:
        materiais = materiais.filter(pk=foco)
    if tabela.isascii() and tabela.isdigit() and len(tabela) <= 18:
        materiais = materiais.filter(tabela_id=tabela)
    if busca:
        materiais = materiais.filter(
            Q(nome__icontains=busca) | Q(ct__icontains=busca) | Q(tabela__nome__icontains=busca)
            | Exists(pecas_do_material.filter(identificacao__icontains=busca))
        )
    if tipo in dict(PecaEstoque.TIPOS):
        pecas = pecas.filter(tipo=tipo)
        materiais = materiais.filter(Exists(pecas_do_material.filter(tipo=tipo)))
    pecas = pecas.annotate(saldo_exibido=Sum(
        MovimentoEstoque.variacao("movimentos__"),
        filter=Q(movimentos__na_lixeira=False), default=0,
    ))
    materiais = materiais.select_related("tabela").order_by("tabela__nome", "nome", "ct", "pk").prefetch_related(
        Prefetch("pecaestoque_set", queryset=pecas, to_attr="pecas_no_estoque")
    )
    pagina = Paginator(materiais, 25).get_page(request.GET.get("pagina"))
    for material in pagina:
        saldos = defaultdict(Decimal)
        for peca in material.pecas_no_estoque:
            peca.saldo_exibido = peca.saldo_exibido.quantize(Decimal("0.001")).normalize()
            medida = peca.unidade or material.unidade
            saldos[medida] += peca.saldo_exibido
        material.saldos_por_medida = [
            (saldos[medida].normalize(), sigla)
            for medida, sigla in (("METRO", "m"), ("UNIDADE", "peças"))
            if medida in saldos
        ]
    return render(request, TEMPLATES + "estoque.html", {
        "form": form, "pagina": pagina, "busca": busca, "tipo": tipo, "tabela": tabela, "foco": foco,
        "tipos": PecaEstoque.TIPOS, "tabelas": tabelas, "cadastro_aberto": bool(inicial_form),
    })


@login_required(login_url="/")
@never_cache
def estoque_saldos(request):
    pecas_ativas = Q(pecaestoque__na_lixeira=False)
    movimentos_ativos = Q(pecaestoque__movimentos__na_lixeira=False)
    variacao = MovimentoEstoque.variacao("pecaestoque__movimentos__")
    anotacoes = {}
    for sigla, medida in (("metros", "METRO"), ("pecas", "UNIDADE")):
        filtro = pecas_ativas & (
            Q(pecaestoque__unidade=medida) | Q(pecaestoque__unidade="", unidade=medida)
        )
        anotacoes[f"total_{sigla}"] = Sum(variacao, filter=filtro & movimentos_ativos, default=0)
        anotacoes[f"registros_{sigla}"] = Count("pecaestoque", distinct=True, filter=filtro)

    materiais = _catalogo_estoque().select_related("tabela").annotate(
        **anotacoes
    ).order_by("tabela__nome", "nome", "ct", "pk")
    com_contagem, pendentes = [], []
    disponiveis = zerados = 0
    for material in materiais:
        material.total_metros = material.total_metros.quantize(Decimal("0.001")).normalize()
        material.total_pecas = material.total_pecas.quantize(Decimal("0.001")).normalize()
        if not material.tem_estoque:
            material.situacao = "pendente"
            pendentes.append(material)
        else:
            com_contagem.append(material)
            if material.total_metros > 0 or material.total_pecas > 0:
                material.situacao = "disponivel"
                disponiveis += 1
            else:
                material.situacao = "zerado"
                zerados += 1

    contexto = {
        "com_contagem": com_contagem, "pendentes": pendentes,
        "disponiveis": disponiveis, "zerados": zerados,
    }
    if request.GET.get("parcial") == "1":
        resposta = render(request, TEMPLATES + "estoque_saldos_conteudo.html", contexto)
        resposta["X-Gestao-Saldos"] = "1"
        return resposta
    return render(request, TEMPLATES + "estoque_saldos.html", contexto)


@login_required(login_url="/")
def financeiro(request):
    pedidos = Pedido.objects.filter(na_lixeira=False).exclude(status="CANCELADO").annotate(
        recebido=Sum("pagamentos__valor", filter=Q(
            pagamentos__na_lixeira=False
        ), default=0)
    )
    return render(request, TEMPLATES + "financeiro.html", {"pedidos": pedidos})


def _lancamento(request, pk, modelo, form_class, campo, rota, url_retorno=None):
    form = form_class(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        try:
            with transaction.atomic():
                pai = get_object_or_404(modelo.objects.select_for_update(), pk=pk, na_lixeira=False)
                if form.is_valid():
                    objeto = form.save(commit=False)
                    setattr(objeto, campo, pai)
                    validar_lancamento(objeto)
                    objeto.save()
                    messages.success(request, "Lançamento registrado.")
                    return redirect(url_retorno or reverse(rota, kwargs={"pk": pk}))
        except ValidationError as erro:
            form.add_error(None, erro)
        except DatabaseError as erro:
            _erro(request, erro)
    pai = get_object_or_404(modelo, pk=pk, na_lixeira=False)
    return pai, form


@login_required(login_url="/")
def estoque_detalhe(request, pk):
    url_retorno = None
    if request.method == "POST" and request.POST.get("origem") == "lista":
        filtros = {chave: request.GET[chave] for chave in ("busca", "tipo", "tabela", "pagina", "foco") if request.GET.get(chave)}
        url_retorno = reverse("estoque", query=filtros)
    if request.method == "POST" and request.POST.get("acao") == "contagem":
        peca = get_object_or_404(PecaEstoque, pk=pk, na_lixeira=False)
        form = MovimentoForm()
        contagem = ContagemEstoqueForm(request.POST, prefix="contagem")
        if contagem.is_valid():
            try:
                with transaction.atomic():
                    peca = get_object_or_404(
                        PecaEstoque.objects.select_for_update(), pk=pk, na_lixeira=False
                    )
                    alterado = registrar_contagem_estoque(
                        peca, contagem.cleaned_data["quantidade"], contagem.cleaned_data["saldo_anterior"]
                    )
                mensagem = "Saldo atualizado pela contagem." if alterado else "A contagem já corresponde ao saldo atual."
                messages.success(request, mensagem)
                return redirect(url_retorno or reverse("estoque_detalhe", kwargs={"pk": pk}))
            except ValidationError as erro:
                contagem.add_error(None, erro)
            except DatabaseError as erro:
                _erro(request, erro)
    else:
        resultado = _lancamento(
            request, pk, PecaEstoque, MovimentoForm, "peca", "estoque_detalhe", url_retorno
        )
        if not isinstance(resultado, tuple):
            return resultado
        peca, form = resultado
        contagem = ContagemEstoqueForm(prefix="contagem", initial={"saldo_anterior": peca.saldo()})
    return render(request, TEMPLATES + "estoque_detalhe.html", {
        "peca": peca, "form": form, "contagem": contagem,
        "movimentos": peca.movimentos.filter(na_lixeira=False),
    })


@login_required(login_url="/")
def financeiro_detalhe(request, pk):
    resultado = _lancamento(request, pk, Pedido, PagamentoForm, "pedido", "financeiro_detalhe")
    if not isinstance(resultado, tuple):
        return resultado
    pedido, form = resultado
    recebido = saldo_pago(pedido)
    return render(request, TEMPLATES + "financeiro_detalhe.html", {
        "pedido": pedido, "form": form, "recebido": recebido,
        "saldo": pedido.total - recebido,
        "pagamentos": pedido.pagamentos.filter(na_lixeira=False),
    })


@login_required(login_url="/")
def cadastros_materiais(request):
    tipos = ("materiais", "produtos", "tabelas")
    tipo = request.GET.get("tipo", "materiais")
    if tipo not in tipos:
        raise Http404("Tipo de cadastro inválido.")
    modelo, titulo, campo, excluido, _ = TIPOS[tipo]
    if tipo == "materiais":
        formulario = CadastroMaterialForm
    elif tipo == "tabelas":
        formulario = forms.modelform_factory(modelo, fields=["nome", "descricao"], labels={
            "descricao": "Descrição",
        })
    else:
        formulario = forms.modelform_factory(
            modelo, fields=["nome", "tipo", "material", "preco_metro"],
            labels={"preco_metro": "Preço por metro em R$"}, localized_fields=["preco_metro"],
        )
    editar = request.GET.get("editar") if tipo == "materiais" else None
    if editar and not editar.isdecimal():
        raise Http404("Material inválido.")
    instancia = get_object_or_404(modelo, pk=editar, ativo=True) if editar else None
    form = formulario(request.POST if request.method == "POST" else None, instance=instancia)
    if request.method == "POST":
        try:
            with transaction.atomic():
                if form.is_valid():
                    if editar:
                        material = atualizar_preco(
                            instancia.pk, form.cleaned_data["preco_atual"], request.user
                        )
                        material.somente_metragem = form.cleaned_data["somente_metragem"]
                        material.save(update_fields=["somente_metragem"])
                    else:
                        form.save()
                    messages.success(request, "Cadastro registrado.")
                    return redirect(reverse("cadastros_materiais", query={"tipo": tipo}))
        except ValidationError as erro:
            form.add_error(None, erro)
        except DatabaseError as erro:
            _erro(request, erro)
    busca = request.GET.get("busca", "").strip()
    registros = modelo.objects.filter(**{campo: not excluido}).order_by("nome", "pk")
    if busca:
        registros = registros.filter(nome__icontains=busca)
    return render(request, TEMPLATES + "cadastros.html", {
        "opcoes": [(chave, TIPOS[chave][1]) for chave in tipos],
        "tipo": tipo, "titulo": titulo, "busca": busca, "form": form, "editando": instancia,
        "pagina": Paginator(registros, 25).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="/")
def ordem_detalhe(request, pk):
    ordem = get_object_or_404(
        OrdemProducao.objects.select_related("pedido"),
        pk=pk, na_lixeira=False,
    )
    return render(request, TEMPLATES + "ordem.html", {"ordem": ordem})


@login_required(login_url="/")
def despesas(request):
    form = DespesaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Despesa cadastrada.")
        return redirect("despesas")

    ativas = Despesa.objects.filter(na_lixeira=False)
    pagina = Paginator(ativas, 25).get_page(request.GET.get("pagina"))
    return render(request, TEMPLATES + "despesas.html", {"form": form, "pagina": pagina})
