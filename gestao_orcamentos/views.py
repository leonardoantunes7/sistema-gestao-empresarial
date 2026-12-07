from datetime import timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login as auth_login
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Q, Sum
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Cliente, ContaFornecedor, Fornecedor, MaterialPreco, Orcamento, PecaEstoque, Pedido, TabelaPreco
from .forms import ClienteForm, FornecedorForm, MaterialPrecoForm


# ==========================================
# LOGIN DO SISTEMA
# ==========================================

def login(request):

    if request.method == 'POST':
        usuario = request.POST.get('usuario')
        senha = request.POST.get('senha')

        usuario_autenticado = authenticate(
            request,
            username=usuario,
            password=senha
        )

        if usuario_autenticado is not None:

            auth_login(request, usuario_autenticado)

            return redirect('/painel/')

        else:
            messages.error(
                request,
                'Usuário ou senha incorretos.'
            )

    return render(
        request,
        'gestao_orcamentos/login.html'
    )


# ==========================================
# PAINEL PRINCIPAL
# ==========================================

@login_required(login_url='/')
def painel(request):
    hoje = timezone.localdate()
    pedidos = Pedido.objects.filter(na_lixeira=False, status__in=("ABERTO", "EM_PRODUCAO", "PRONTO"))
    contas = ContaFornecedor.objects.filter(vencimento__lte=hoje + timedelta(days=7)).annotate(
        pago=Sum("pagamentos__valor", default=0)
    ).filter(pago__lt=F("valor")).select_related("fornecedor").order_by("vencimento", "pk")
    return render(request, "gestao_orcamentos/painel.html", {
        "hoje": hoje,
        "total_orcamentos": Orcamento.objects.filter(na_lixeira=False, status="RASCUNHO").count(),
        "total_pedidos": pedidos.count(),
        "total_estoque": PecaEstoque.objects.filter(na_lixeira=False).count(),
        "pedidos_em_andamento": pedidos.order_by(F("previsao_entrega").asc(nulls_last=True), "-pk")[:5],
        "contas_proximas": contas[:5],
    })


# ==========================================
# ATENDIMENTO E PESQUISA DE CLIENTES
# ==========================================

@login_required(login_url='/')
def atendimento(request):

    busca = request.GET.get('busca', '').strip()

    clientes = Cliente.objects.filter(
        ativo=True
    )

    if busca:

        clientes = clientes.filter(
            Q(nome__icontains=busca) |
            Q(telefone__icontains=busca)
        )

    contexto = {
        'clientes': clientes,
        'busca': busca,
    }

    return render(
        request,
        'gestao_orcamentos/atendimento.html',
        contexto
    )


# ==========================================
# CADASTRO DE CLIENTES
# ==========================================

@login_required(login_url='/')
def cadastro_cliente(request):

    if request.method == 'POST':

        formulario = ClienteForm(request.POST)

        if formulario.is_valid():

            formulario.save()

            messages.success(
                request,
                'Cliente cadastrado com sucesso!'
            )

            return redirect('/atendimento/')

        else:

            messages.error(
                request,
                'Verifique os dados informados.'
            )

    else:

        formulario = ClienteForm()

    contexto = {
        'form': formulario,
        'modo_edicao': False,
    }

    return render(
        request,
        'gestao_orcamentos/cadastro_cliente.html',
        contexto
    )


# ==========================================
# EDIÇÃO DE CLIENTES
# ==========================================

@login_required(login_url='/')
def editar_cliente(request, cliente_id):

    cliente = get_object_or_404(
        Cliente,
        id=cliente_id,
        ativo=True
    )

    if request.method == 'POST':

        formulario = ClienteForm(
            request.POST,
            instance=cliente
        )

        if formulario.is_valid():

            formulario.save()

            messages.success(
                request,
                'Cliente atualizado com sucesso!'
            )

            return redirect('/atendimento/')

        else:

            messages.error(
                request,
                'Verifique os dados informados.'
            )

    else:

        formulario = ClienteForm(
            instance=cliente
        )

    contexto = {
        'form': formulario,
        'cliente': cliente,
        'modo_edicao': True,
    }

    return render(
        request,
        'gestao_orcamentos/cadastro_cliente.html',
        contexto
    )


# ==========================================
# EXCLUSÃO SEGURA DE CLIENTES
# ==========================================

@login_required(login_url='/')
@require_POST
def excluir_cliente(request, cliente_id):

    cliente = get_object_or_404(
        Cliente,
        id=cliente_id,
        ativo=True
    )

    cliente.ativo = False
    cliente.save(update_fields=['ativo'])

    messages.success(
        request,
        'Cliente enviado à lixeira.'
    )

    return redirect('/atendimento/')


# ==========================================
# LISTAGEM E PESQUISA DE FORNECEDORES
# ==========================================

@login_required(login_url='/')
def fornecedores(request):

    busca = request.GET.get('busca', '').strip()

    fornecedores_lista = Fornecedor.objects.filter(
        ativo=True
    )

    if busca:

        fornecedores_lista = fornecedores_lista.filter(
            Q(nome__icontains=busca) |
            Q(cpf_cnpj__icontains=busca) |
            Q(telefone__icontains=busca)
        )

    fornecedores_lista = fornecedores_lista.order_by('nome')

    contexto = {
        'fornecedores': fornecedores_lista,
        'busca': busca,
    }

    return render(
        request,
        'gestao_orcamentos/fornecedores.html',
        contexto
    )


# ==========================================
# CADASTRO DE FORNECEDORES
# ==========================================

@login_required(login_url='/')
def cadastro_fornecedor(request):

    if request.method == 'POST':

        formulario = FornecedorForm(request.POST)

        if formulario.is_valid():

            formulario.save()

            messages.success(
                request,
                'Fornecedor cadastrado com sucesso!'
            )

            return redirect('/fornecedores/')

        else:

            messages.error(
                request,
                'Verifique os dados informados.'
            )

    else:

        formulario = FornecedorForm()

    contexto = {
        'form': formulario,
        'modo_edicao': False,
    }

    return render(
        request,
        'gestao_orcamentos/cadastro_fornecedor.html',
        contexto
    )


# ==========================================
# EDIÇÃO DE FORNECEDORES
# ==========================================

@login_required(login_url='/')
def editar_fornecedor(request, fornecedor_id):

    fornecedor = get_object_or_404(
        Fornecedor,
        id=fornecedor_id,
        ativo=True
    )

    if request.method == 'POST':

        formulario = FornecedorForm(
            request.POST,
            instance=fornecedor
        )

        if formulario.is_valid():

            formulario.save()

            messages.success(
                request,
                'Fornecedor atualizado com sucesso!'
            )

            return redirect('/fornecedores/')

        else:

            messages.error(
                request,
                'Verifique os dados informados.'
            )

    else:

        formulario = FornecedorForm(
            instance=fornecedor
        )

    contexto = {
        'form': formulario,
        'fornecedor': fornecedor,
        'modo_edicao': True,
    }

    return render(
        request,
        'gestao_orcamentos/cadastro_fornecedor.html',
        contexto
    )


# ==========================================
# EXCLUSÃO SEGURA DE FORNECEDORES
# ==========================================

@login_required(login_url='/')
@require_POST
def excluir_fornecedor(request, fornecedor_id):

    fornecedor = get_object_or_404(
        Fornecedor,
        id=fornecedor_id,
        ativo=True
    )

    fornecedor.ativo = False
    fornecedor.save(update_fields=['ativo'])

    messages.success(
        request,
        'Fornecedor enviado à lixeira.'
    )

    return redirect('/fornecedores/')


# ==========================================
# TABELA DE MATERIAIS - SISTEMA DE GESTÃO
# ==========================================

@login_required(login_url='/')
def materiais(request):

    # Tipos de chapas da planilha original
    tipos_chapa = [
        'PT/BR 28',
        'PT/BR 26',
        'GALVALUME 28',
        'GALVALUME 26',
        'GALVANIZADO 28',
        'GALVANIZADO 26',
        'ALUMÍNIO 0,7',
        'ALUMINIO 0,6',
    ]

    # CT identifica a especificação da chapa.
    # Não representa a quantidade de metros.
    cts = [
        '10', '15', '20', '25', '28',
        '30', '33', '35', '40', '45',
        '50', '55', '60', '65', '70',
        '75', '80', '85', '90', '95',
        '100', '1,2',
    ]

    busca = request.GET.get('busca', '').strip()

    # Consulta somente os materiais ativos
    registros = MaterialPreco.objects.filter(
        ativo=True, tabela__ativa=True
    ).select_related('tabela')

    if busca:
        registros = registros.filter(
            Q(nome__icontains=busca) |
            Q(ct__icontains=busca) |
            Q(tabela__nome__icontains=busca)
        )

    # ==========================================
    # ORGANIZAÇÃO DOS PREÇOS DAS CHAPAS
    # ==========================================

    precos = {}

    for material in registros:

        chave = (
            material.ct,
            material.nome.upper()
        )

        precos[chave] = material.preco_atual

    linhas_chapas = []

    for ct in cts:

        valores = []

        for tipo in tipos_chapa:

            preco = precos.get(
                (ct, tipo.upper())
            )

            valores.append(preco)

        linhas_chapas.append({
            'ct': ct,
            'valores': valores,
        })

    # ==========================================
    # ORDEM ORIGINAL DOS PRODUTOS
    # ==========================================

    ordem_produtos = [
        'Sachê Solufix',
        'PU Construção',
        'PU Construção Sachê',
        'Parafuso',
        'COND. 28',
        'COND. 40',
        'COND. 40 BR/PT',
        'COND. 33',
        'COND. 33 BR/PT',
        'COND. 33 Galvalume',
        'COND. 40 Galvalume',
        'COND. 33 Alum.',
        'Broca HSS 4 mm',
        'Cx Rebite',
        'SC Brocante',
        'Rebite 310 100 um',
        'Broca 6mm Videa',
        'Broca HSS 3,5 mm',
        'Sachê Argacon',
        'Cx Ponta Agulha',
        'Cx Brocante',
        'Sc Ponta Agulha',
        'Duto 8"',
        'Duto 9"',
        'Duto 10"',
        'Duto 12"',
        'Patamar 8"',
        'Patamar 9"',
        'Patamar 10"',
        'Curva 8"',
        'Curva 9"',
        'Curva 10"',
        'Chapéu 8"',
        'Chapéu 9"',
        'Chapéu 10"',
        'COND 40 Alum',
    ]

    # Busca os produtos que não possuem CT
    produtos_cadastrados = {
        produto.nome.casefold(): produto
        for produto in registros.filter(ct='')
    }

    # Mantém todos os produtos na ordem original,
    # mesmo que ainda não estejam cadastrados.
    produtos = []

    for nome in ordem_produtos:

        produto = produtos_cadastrados.get(
            nome.casefold()
        )

        produtos.append({
            'nome': nome,
            'preco_atual': (
                produto.preco_atual
                if produto is not None
                else None
            ),
        })

    # ==========================================
    # CONTEXTO ENVIADO AO HTML
    # ==========================================

    contexto = {
        'tipos_chapa': tipos_chapa,
        'linhas_chapas': linhas_chapas,
        'produtos': produtos,
        'busca': busca,
    }

    return render(
        request,
        'gestao_orcamentos/materiais.html',
        contexto
    )