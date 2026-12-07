from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum

from .models import (
    Cliente, Despesa, EventoComercial, Fornecedor, MaterialPreco, MovimentoEstoque,
    Orcamento, OrdemProducao, Pagamento, PecaEstoque, Pedido, Produto,
    RelatorioFinanceiro, TabelaPreco,
    somente_numeros,
)

TIPOS = {
    "clientes": (Cliente, "Clientes", "ativo", False, "atendimento"),
    "fornecedores": (Fornecedor, "Fornecedores", "ativo", False, "fornecedores"),
    "materiais": (MaterialPreco, "Materiais e preços", "ativo", False, "cadastros_materiais"),
    "produtos": (Produto, "Produtos", "ativo", False, "cadastros_materiais"),
    "tabelas": (TabelaPreco, "Tabelas de preços", "ativa", False, "cadastros_materiais"),
    "orcamentos": (Orcamento, "Orçamentos", "na_lixeira", True, "orcamentos"),
    "pedidos": (Pedido, "Pedidos", "na_lixeira", True, "pedidos"),
    "producao": (OrdemProducao, "Ordens de produção", "na_lixeira", True, "producao"),
    "estoque": (PecaEstoque, "Bobinas e sobras", "na_lixeira", True, "estoque"),
    "movimentos": (MovimentoEstoque, "Movimentações de estoque", "na_lixeira", True, "estoque"),
    "recebimentos": (Pagamento, "Recebimentos", "na_lixeira", True, "financeiro"),
    "despesas": (Despesa, "Despesas", "na_lixeira", True, "despesas"),
    "relatorios_financeiros": (
        RelatorioFinanceiro, "Relatórios financeiros", "na_lixeira", True, "relatorios_financeiros",
    ),
}


def saldo_pago(pedido):
    return pedido.pagamentos.filter(na_lixeira=False).aggregate(
        total=Sum("valor", default=Decimal("0.00"))
    )["total"].quantize(Decimal("0.01"))


def validar_lancamento(objeto, restaurar=True):
    if isinstance(objeto, MovimentoEstoque):
        if objeto.automatico:
            raise ValidationError("Esta movimentação pertence ao histórico de um pedido.")
        if objeto.peca.na_lixeira:
            raise ValidationError("Restaure a bobina ou sobra antes de alterar a movimentação.")
        if objeto.peca.unidade_estoque == "UNIDADE" and objeto.quantidade != objeto.quantidade.to_integral_value():
            raise ValidationError("Produtos por unidade exigem quantidade inteira.")
        variacao = objeto.quantidade if objeto.tipo == "ENTRADA" else -objeto.quantidade
        if objeto.peca.saldo() + (variacao if restaurar else -variacao) < 0:
            raise ValidationError("Esta ação deixaria o saldo de estoque negativo.")
    if isinstance(objeto, Pagamento) and restaurar:
        pedido = objeto.pedido
        if pedido.na_lixeira or pedido.status == "CANCELADO":
            raise ValidationError("O pedido precisa estar ativo e válido para receber pagamentos.")
        if saldo_pago(pedido) + objeto.valor > pedido.total:
            raise ValidationError("O valor ultrapassa o saldo a receber deste pedido.")


def baixar_estoque_pedido(pedido, itens):
    quantidades = defaultdict(Decimal)
    materiais = {}
    for item in itens:
        quantidades[item.material_id, item.unidade] += item.quantidade
        materiais[item.material_id] = item.material

    pecas = list(
        PecaEstoque.objects.select_for_update().filter(
            material_id__in=materiais, na_lixeira=False
        ).order_by("pk")
    )
    saldos = {
        linha["peca_id"]: linha["saldo"].quantize(Decimal("0.001"))
        for linha in MovimentoEstoque.objects.filter(peca__in=pecas, na_lixeira=False)
        .values("peca_id").annotate(saldo=Sum(MovimentoEstoque.variacao())).order_by()
    }
    por_material = defaultdict(list)
    for peca in pecas:
        medida = peca.unidade or materiais[peca.material_id].unidade
        por_material[peca.material_id, medida].append(peca)

    movimentos = []
    for (material_id, medida), restante in quantidades.items():
        grupo = por_material.get((material_id, medida))
        if not grupo:
            continue
        material = materiais[material_id]
        unidade = "m" if medida == "METRO" else "un."
        limite = Decimal("999999999.999") if unidade == "m" else Decimal("999999999")
        for peca in grupo:
            baixa = min(restante, max(saldos.get(peca.pk, 0), 0))
            restante -= baixa
            while baixa:
                quantidade = min(baixa, limite)
                movimentos.append(MovimentoEstoque(
                    peca=peca, pedido=pedido, automatico=True, tipo="SAIDA", quantidade=quantidade,
                    observacao=f"Baixa automática do pedido {pedido}.",
                ))
                baixa -= quantidade
            if not restante:
                break
        if restante:
            raise ValidationError(
                f"Estoque insuficiente para {material}. "
                f"Faltam {format(restante.normalize(), 'f').replace('.', ',')} {unidade}. "
                "Confira o saldo antes de gerar o pedido."
            )
    MovimentoEstoque.objects.bulk_create(movimentos)


def devolver_estoque_pedido(pedido):
    saidas = list(pedido.movimentos_estoque.filter(tipo="SAIDA", automatico=True, na_lixeira=False))
    pecas = {
        peca.pk: peca
        for peca in PecaEstoque.objects.select_for_update().filter(
            pk__in={saida.peca_id for saida in saidas}
        ).order_by("pk")
    }
    if any(peca.na_lixeira for peca in pecas.values()):
        raise ValidationError("Restaure as peças do pedido na lixeira antes de cancelar.")
    MovimentoEstoque.objects.bulk_create([
        MovimentoEstoque(
            peca_id=saida.peca_id, pedido=pedido, automatico=True, tipo="ENTRADA",
            quantidade=saida.quantidade, observacao=f"Devolução por cancelamento do pedido {pedido}.",
        )
        for saida in saidas
    ])


def registrar_contagem_estoque(peca, quantidade, saldo_anterior=None):
    saldo = peca.saldo()
    if saldo_anterior is not None and saldo != saldo_anterior:
        raise ValidationError("O saldo mudou desde que você abriu a página. Reabra a tela e confira a contagem antes de salvar.")
    diferenca = quantidade - saldo
    if not diferenca:
        return False
    movimento = MovimentoEstoque(
        peca=peca,
        tipo="ENTRADA" if diferenca > 0 else "SAIDA",
        quantidade=abs(diferenca),
        observacao="Saldo inicial na loja" if saldo_anterior is None else "Ajuste por contagem física na loja",
    )
    movimento.full_clean()
    validar_lancamento(movimento)
    movimento.save()
    return True


def alterar_lixeira(objeto, tipo, restaurar, usuario):
    _, _, campo, excluido, _ = TIPOS[tipo]
    destino = not excluido if restaurar else excluido
    if getattr(objeto, campo) == destino:
        return False

    validar_lancamento(objeto, restaurar)
    if restaurar:
        if tipo in ("clientes", "fornecedores"):
            validar_cadastro_restaurado(objeto)
        if tipo == "materiais" and not objeto.tabela.ativa:
            raise ValidationError("Restaure primeiro a tabela de preços deste material.")
        if tipo == "producao" and objeto.pedido.na_lixeira:
            raise ValidationError("Restaure o pedido vinculado antes de restaurar a ordem.")
    else:
        if tipo == "pedidos":
            if objeto.pagamentos.filter(na_lixeira=False).exists():
                raise ValidationError("Envie primeiro os recebimentos deste pedido à lixeira.")
            if OrdemProducao.objects.filter(pedido=objeto, na_lixeira=False).exists():
                raise ValidationError("Envie primeiro a ordem de produção vinculada à lixeira.")
        if tipo == "tabelas" and objeto.materiais.filter(ativo=True).exists():
            raise ValidationError("Envie primeiro os materiais ativos desta tabela à lixeira.")
        if tipo == "estoque" and objeto.movimentos.filter(na_lixeira=False).exists():
            raise ValidationError("Envie primeiro as movimentações desta peça à lixeira.")

    setattr(objeto, campo, destino)
    campos = [campo]
    if tipo in ("orcamentos", "pedidos"):
        objeto.versao += 1
        campos.extend(["versao", "atualizado_em"])
        EventoComercial.objects.create(
            orcamento=objeto.orcamento if tipo == "pedidos" else objeto,
            pedido=objeto if tipo == "pedidos" else None,
            usuario=usuario,
            descricao="Restaurado da lixeira." if restaurar else "Enviado à lixeira.",
        )
    objeto.save(update_fields=campos)
    return True


def validar_cadastro_restaurado(objeto):
    # Compare os dados normalizados também em cadastros de versões anteriores.
    ativos = type(objeto).objects.filter(ativo=True).exclude(pk=objeto.pk)
    documento = somente_numeros(objeto.cpf_cnpj or "")
    telefone = somente_numeros(objeto.telefone or "")
    for outro_documento, outro_telefone in ativos.values_list("cpf_cnpj", "telefone"):
        if documento and documento == somente_numeros(outro_documento or ""):
            raise ValidationError("Já existe um cadastro ativo com este CPF/CNPJ.")
        if telefone and telefone == somente_numeros(outro_telefone or ""):
            raise ValidationError("Já existe um cadastro ativo com este telefone.")
