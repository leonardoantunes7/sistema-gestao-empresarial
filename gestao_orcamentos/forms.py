from decimal import Decimal
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError

from .models import (
    Cliente,
    Fornecedor,
    MaterialPreco,
    somente_numeros,
)


# ==========================================
# FORMULÁRIO DE CLIENTES
# ==========================================

class ClienteForm(forms.ModelForm):

    class Meta:
        model = Cliente

        fields = [
            'nome',
            'cpf_cnpj',
            'telefone',
            'cep',
            'logradouro',
            'bairro',
            'cidade',
            'estado',
            'endereco',
            'observacoes',
        ]

        widgets = {
            'nome': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'cpf_cnpj': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'telefone': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'cep': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'logradouro': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'bairro': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'cidade': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'estado': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'endereco': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'observacoes': forms.Textarea(attrs={
                'class': 'campo-formulario',
            }),
        }

    def clean_cpf_cnpj(self):
        documento = self.cleaned_data.get('cpf_cnpj', '')
        documento_numerico = somente_numeros(documento)

        if not documento_numerico:
            return documento

        clientes = Cliente.objects.filter(ativo=True)

        if self.instance.pk:
            clientes = clientes.exclude(
                pk=self.instance.pk
            )

        for cliente in clientes.only('cpf_cnpj'):
            documento_existente = somente_numeros(
                cliente.cpf_cnpj
            )

            if documento_existente == documento_numerico:
                raise ValidationError(
                    'Já existe um cliente ativo com este CPF/CNPJ.'
                )

        return documento

    def clean_telefone(self):
        telefone = self.cleaned_data.get('telefone', '')
        telefone_numerico = somente_numeros(telefone)

        clientes = Cliente.objects.filter(ativo=True)

        if self.instance.pk:
            clientes = clientes.exclude(
                pk=self.instance.pk
            )

        for cliente in clientes.only('telefone'):
            telefone_existente = somente_numeros(
                cliente.telefone
            )

            if telefone_existente == telefone_numerico:
                raise ValidationError(
                    'Já existe um cliente ativo com este telefone.'
                )

        return telefone


# ==========================================
# FORMULÁRIO DE FORNECEDORES
# ==========================================

class FornecedorForm(forms.ModelForm):

    class Meta:
        model = Fornecedor

        fields = [
            'nome',
            'nome_fantasia',
            'cpf_cnpj',
            'telefone',
            'email',
            'cep',
            'logradouro',
            'numero',
            'complemento',
            'bairro',
            'cidade',
            'estado',
            'observacoes',
        ]

        widgets = {
            'nome': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'nome_fantasia': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'cpf_cnpj': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'telefone': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'email': forms.EmailInput(attrs={
                'class': 'campo-formulario',
            }),
            'cep': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'logradouro': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'numero': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'complemento': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'bairro': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'cidade': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'estado': forms.TextInput(attrs={
                'class': 'campo-formulario',
            }),
            'observacoes': forms.Textarea(attrs={
                'class': 'campo-formulario',
                'rows': 4,
            }),
        }

    def clean_cpf_cnpj(self):
        documento = self.cleaned_data.get('cpf_cnpj', '')
        documento_numerico = somente_numeros(documento)

        if not documento_numerico:
            return documento

        fornecedores = Fornecedor.objects.filter(
            ativo=True
        )

        if self.instance.pk:
            fornecedores = fornecedores.exclude(
                pk=self.instance.pk
            )

        for fornecedor in fornecedores.only('cpf_cnpj'):
            documento_existente = somente_numeros(
                fornecedor.cpf_cnpj
            )

            if documento_existente == documento_numerico:
                raise ValidationError(
                    'Já existe um fornecedor ativo com este CPF/CNPJ.'
                )

        return documento

    def clean_telefone(self):
        telefone = self.cleaned_data.get('telefone', '')
        telefone_numerico = somente_numeros(telefone)

        fornecedores = Fornecedor.objects.filter(
            ativo=True
        )

        if self.instance.pk:
            fornecedores = fornecedores.exclude(
                pk=self.instance.pk
            )

        for fornecedor in fornecedores.only('telefone'):
            telefone_existente = somente_numeros(
                fornecedor.telefone
            )

            if telefone_existente == telefone_numerico:
                raise ValidationError(
                    'Já existe um fornecedor ativo com este telefone.'
                )

        return telefone


# ==========================================
# FORMULÁRIO DE MATERIAIS
# ==========================================

class MaterialPrecoForm(forms.ModelForm):

    class Meta:
        model = MaterialPreco

        fields = [
            'tabela',
            'nome',
            'ct',
            'unidade',
            'preco_atual',
            'ativo',
        ]

        widgets = {
            'nome': forms.TextInput(attrs={
                'placeholder': 'Nome do material',
            }),
            'ct': forms.TextInput(attrs={
                'placeholder': 'CT, quando aplicável',
            }),
            'preco_atual': forms.NumberInput(attrs={
                'step': '0.01',
                'min': '0',
            }),
        }

    def clean_preco_atual(self):
        preco = self.cleaned_data['preco_atual']

        if preco is None or preco < Decimal('0.00'):
            raise ValidationError(
                'Informe um preço válido.'
            )

        return preco


# ==========================================
# FORMULÁRIO DE IMPORTAÇÃO DE PREÇOS
# ==========================================

class ImportacaoPrecoForm(forms.Form):

    TAMANHO_MAXIMO = 2 * 1024 * 1024

    arquivo = forms.FileField(
        label='Arquivo CSV de preços',
        allow_empty_file=False,
        help_text=(
            'Selecione um arquivo .csv de até 2 MB, '
            'no formato da tabela de preços.'
        ),
        widget=forms.ClearableFileInput(attrs={
            'class': 'campo-formulario',
            'accept': '.csv',
        }),
        error_messages={
            'required': 'Selecione o arquivo CSV.',
            'empty': 'O arquivo selecionado está vazio.',
        },
    )

    def clean_arquivo(self):
        arquivo = self.cleaned_data['arquivo']

        extensao = Path(arquivo.name).suffix.lower()

        if extensao != '.csv':
            raise ValidationError(
                'Selecione um arquivo com extensão .csv.'
            )

        if arquivo.size > self.TAMANHO_MAXIMO:
            raise ValidationError(
                'O arquivo deve ter no máximo 2 MB.'
            )

        return arquivo