from django.contrib.auth.views import (
    LogoutView, PasswordResetCompleteView, PasswordResetConfirmView, PasswordResetDoneView,
)
from django.urls import path, reverse_lazy

from . import views, views_importacao, views_comercial, views_financeiro
from .views_conta import RecuperarSenhaView

CONTA = "gestao_orcamentos/conta/"

urlpatterns = [
    # ==========================================
    # LOGIN E PAINEL
    # ==========================================
    path(
        "",
        views.login,
        name="login",
    ),
    path(
        "painel/",
        views.painel,
        name="painel",
    ),
    path("sair/", LogoutView.as_view(next_page="login"), name="sair"),
    path(
        "esqueci-minha-senha/",
        RecuperarSenhaView.as_view(
            template_name=CONTA + "recuperar_senha.html",
            email_template_name=CONTA + "email_recuperacao.txt",
            subject_template_name=CONTA + "assunto_recuperacao.txt",
            success_url=reverse_lazy("recuperacao_solicitada"),
        ),
        name="recuperar_senha",
    ),
    path(
        "esqueci-minha-senha/solicitada/",
        PasswordResetDoneView.as_view(template_name=CONTA + "recuperacao_solicitada.html"),
        name="recuperacao_solicitada",
    ),
    path(
        "redefinir-senha/<uidb64>/<token>/",
        PasswordResetConfirmView.as_view(
            template_name=CONTA + "redefinir_senha.html",
            success_url=reverse_lazy("senha_redefinida"),
        ),
        name="redefinir_senha",
    ),
    path(
        "senha-redefinida/",
        PasswordResetCompleteView.as_view(template_name=CONTA + "senha_redefinida.html"),
        name="senha_redefinida",
    ),
    # ==========================================
    # CLIENTES
    # ==========================================
    path(
        "atendimento/",
        views.atendimento,
        name="atendimento",
    ),
    path(
        "cadastro-cliente/",
        views.cadastro_cliente,
        name="cadastro_cliente",
    ),
    path(
        "clientes/editar/<int:cliente_id>/",
        views.editar_cliente,
        name="editar_cliente",
    ),
    path(
        "clientes/excluir/<int:cliente_id>/",
        views.excluir_cliente,
        name="excluir_cliente",
    ),
    # ==========================================
    # FORNECEDORES
    # ==========================================
    path(
        "fornecedores/",
        views.fornecedores,
        name="fornecedores",
    ),
    path(
        "fornecedores/cadastrar/",
        views.cadastro_fornecedor,
        name="cadastro_fornecedor",
    ),
    path(
        "fornecedores/editar/<int:fornecedor_id>/",
        views.editar_fornecedor,
        name="editar_fornecedor",
    ),
    path(
        "fornecedores/excluir/<int:fornecedor_id>/",
        views.excluir_fornecedor,
        name="excluir_fornecedor",
    ),
    # ==========================================
    # MATERIAIS E IMPORTAÇÃO
    # ==========================================
    path(
        "materiais/",
        views.materiais,
        name="materiais",
    ),
    path(
        "materiais/importar/",
        views_importacao.importar_precos,
        name="importar_precos",
    ),
]

urlpatterns += [
    path("orcamentos/", views_comercial.orcamentos, name="orcamentos"),
    path("orcamentos/novo/", views_comercial.orcamento_form, name="orcamento_novo"),
    path(
        "orcamentos/<int:pk>/",
        views_comercial.orcamento_detalhe,
        name="orcamento_detalhe",
    ),
    path(
        "orcamentos/<int:pk>/editar/",
        views_comercial.orcamento_form,
        name="orcamento_editar",
    ),
    path(
        "orcamentos/<int:pk>/acao/",
        views_comercial.orcamento_acao,
        name="orcamento_acao",
    ),
    path("pedidos/", views_comercial.pedidos, name="pedidos"),
    path("pedidos/<int:pk>/", views_comercial.pedido_detalhe, name="pedido_detalhe"),
    path("pedidos/<int:pk>/acao/", views_comercial.pedido_acao, name="pedido_acao"),
]


from . import views_operacao, views_fornecedores_financeiro

urlpatterns += [
    path("lixeira/", views_operacao.lixeira, name="lixeira"),
    path(
        "lixeira/<str:tipo>/<int:pk>/excluir-permanentemente/",
        views_operacao.lixeira_exclusao_permanente,
        name="lixeira_exclusao_permanente",
    ),
    path("lixeira/<str:tipo>/<int:pk>/<str:acao>/", views_operacao.lixeira_acao, name="lixeira_acao"),
    path("clientes/<int:pk>/historico/", views_operacao.historico_cliente, name="historico_cliente"),
    path("producao/", views_operacao.producao, name="producao"),
    path("producao/<int:pk>/", views_operacao.ordem_detalhe, name="ordem_detalhe"),
    path("estoque/", views_operacao.estoque, name="estoque"),
    path("estoque/saldos/", views_operacao.estoque_saldos, name="estoque_saldos"),
    path("estoque/<int:pk>/", views_operacao.estoque_detalhe, name="estoque_detalhe"),
    path("financeiro/", views_operacao.financeiro, name="financeiro"),
    path("financeiro/fornecedores/", views_fornecedores_financeiro.contas, name="contas_fornecedores"),
    path("financeiro/fornecedores/<int:pk>/", views_fornecedores_financeiro.detalhe, name="conta_fornecedor"),
    path("financeiro/despesas/", views_operacao.despesas, name="despesas"),
    path("financeiro/despesas/<int:pk>/editar/", views_financeiro.despesa_editar, name="despesa_editar"),
    path("financeiro/despesas/<int:pk>/excluir/", views_financeiro.despesa_excluir, name="despesa_excluir"),
    path("financeiro/relatorios/", views_financeiro.relatorios, name="relatorios_financeiros"),
    path("financeiro/relatorios/<int:pk>/", views_financeiro.relatorio_detalhe, name="relatorio_financeiro"),
    path("financeiro/relatorios/<int:pk>/editar/", views_financeiro.relatorio_editar, name="relatorio_financeiro_editar"),
    path("financeiro/relatorios/<int:pk>/excluir/", views_financeiro.relatorio_excluir, name="relatorio_financeiro_excluir"),
    path("financeiro/<int:pk>/", views_operacao.financeiro_detalhe, name="financeiro_detalhe"),
    path("materiais/cadastros/", views_operacao.cadastros_materiais, name="cadastros_materiais"),
]
