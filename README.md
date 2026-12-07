# Sistema de Gestão Empresarial

Aplicação web em português para gestão comercial e operacional, com interface responsiva. Versão demonstrativa sem banco de dados de produção.

## Funcionalidades

- Clientes, fornecedores e materiais
- Importação de preços, orçamentos e pedidos
- Estoque, produção, financeiro e relatórios
- Autenticação, recuperação de senha e lixeira

## Tecnologias

Python, Django, SQLite, HTML, CSS e JavaScript.

## Instalação local (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py dados_demo
.\.venv\Scripts\python.exe manage.py runserver
```

Abra http://127.0.0.1:8000/ e entre com o usuário criado. Os dados de demonstração são fictícios.

## Testes

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## Configuração

A configuração local gera uma chave temporária quando DJANGO_SECRET_KEY não está definida. Para manter sessões entre reinícios, configure uma chave privada persistente no ambiente. A configuração de produção exige DJANGO_SECRET_KEY e DJANGO_ALLOWED_HOST e aceita DATABASE_URL. Não publique credenciais ou bancos de dados. A configuração local não é adequada para produção.

## Qualidade de software

- 136 testes automatizados aprovados.
- Validacao das configuracoes do Django sem erros.
- Controle de versao com Git.

## Demonstracao do sistema

### Tela de login
![Login](docs/imagens/login.png)

### Painel principal
![Painel](docs/imagens/painel.png)

### Cadastro de clientes
![Clientes](docs/imagens/clientes.png)

### Gestao de orcamentos
![Orcamentos](docs/imagens/orcamentos.png)

### Controle de estoque
![Estoque](docs/imagens/estoque.png)

### Gestao financeira
![Financeiro](docs/imagens/financeiro.png)

