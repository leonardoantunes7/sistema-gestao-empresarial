from django.contrib import admin

admin.site.site_header = "Administração do Sistema de Gestão"
admin.site.site_title = "Sistema de Gestão"
admin.site.index_title = "Administração"

from .models import (
    Produto,
    Cliente,
    TabelaPreco,
    MaterialPreco,
    HistoricoPreco,
)


# ==========================================
# PRODUTOS - PRESERVADO
# ==========================================

class CadastroRecuperavelAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Produto)
class ProdutoAdmin(CadastroRecuperavelAdmin):
    list_display = (
        'nome',
        'tipo',
        'material',
        'preco_metro',
        'ativo',
    )

    search_fields = ('nome', 'material')
    list_filter = ('tipo', 'ativo')


# ==========================================
# CLIENTES - PRESERVADO
# ==========================================

@admin.register(Cliente)
class ClienteAdmin(CadastroRecuperavelAdmin):
    list_display = (
        'nome',
        'telefone',
        'cpf_cnpj',
        'data_cadastro',
        'ativo',
    )

    search_fields = (
        'nome',
        'telefone',
        'cpf_cnpj',
    )

    list_filter = ('ativo',)


# ==========================================
# TABELAS DE PREÇOS
# ==========================================

@admin.register(TabelaPreco)
class TabelaPrecoAdmin(CadastroRecuperavelAdmin):
    list_display = (
        'nome',
        'ativa',
        'criada_em',
    )

    search_fields = ('nome',)
    list_filter = ('ativa',)

    readonly_fields = ('criada_em',)


# ==========================================
# MATERIAIS E PREÇOS
# ==========================================

@admin.register(MaterialPreco)
class MaterialPrecoAdmin(CadastroRecuperavelAdmin):
    list_display = (
        'nome',
        'ct',
        'tabela',
        'unidade',
        'preco_atual',
        'ativo',
    )

    search_fields = (
        'nome',
        'ct',
        'tabela__nome',
    )

    list_filter = (
        'tabela',
        'unidade',
        'ativo',
    )

    # Impede edição direta do preço
    # em materiais já cadastrados.
    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return ('preco_atual',)

        return ()

    # Impede alteração em massa dos preços.
    actions = None


# ==========================================
# HISTÓRICO DE PREÇOS
# ==========================================

@admin.register(HistoricoPreco)
class HistoricoPrecoAdmin(admin.ModelAdmin):
    list_display = (
        'material',
        'preco_anterior',
        'preco_novo',
        'alterado_em',
        'alterado_por',
    )

    search_fields = (
        'material__nome',
        'alterado_por__username',
    )

    list_filter = ('alterado_em',)

    readonly_fields = (
        'material',
        'preco_anterior',
        'preco_novo',
        'alterado_em',
        'alterado_por',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False