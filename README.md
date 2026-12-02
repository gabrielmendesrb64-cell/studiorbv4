# Studio RB — sistema de gestão

Flask + SQLite (WAL) persistente, login com sessão, CSRF, limite de tentativas e histórico de alterações.
Valores em centavos; datas no fuso America/Sao_Paulo; exibição em pt-BR e R$ 0,00.

## Rodar
    pip install -r requirements.txt
    export STUDIO_ADMIN_EMAIL=seu@email.com STUDIO_ADMIN_PASSWORD='SuaSenha123'   # só cria a usuária se o banco estiver vazio
    python run.py                      # desenvolvimento (http://localhost:5000)
    gunicorn run:app --workers 2 --threads 4   # produção

Sem as variáveis acima: `python manage.py create-user "Nome" email@exemplo.com`.
Esqueceu a senha: tela “Esqueci minha senha” ou `python manage.py reset-password email`.

## Publicar: GitHub + Render + Supabase
O banco é escolhido pela variável `DATABASE_URL`: com ela usa PostgreSQL (Supabase); sem ela usa SQLite local
(`instance/studio_rb.db`). No PostgreSQL as tabelas são criadas sozinhas na primeira inicialização e as fotos
dos procedimentos ficam dentro do banco, então nada depende de disco do servidor.

1. **Supabase**: crie o projeto (guarde a senha do banco). Em *Connect*, copie a string **Session pooler**
   (porta 5432, host `...pooler.supabase.com`, usuário `postgres.SEUPROJETO`). O Render só tem IPv4, por isso
   não use a "Direct connection". Se a senha tiver símbolos (`@ : / # %`), troque-os pelo código URL
   (`@` vira `%40`).
2. **GitHub**: repositório **privado** com o conteúdo desta pasta (a pasta `instance/` já é ignorada).
3. **Render**: *New → Web Service* ligado ao repositório (ou *Blueprint*, que lê o `render.yaml`).
   Build: `pip install -r requirements.txt`. Start: `gunicorn run:app --workers 2 --threads 4 --timeout 60 --bind 0.0.0.0:$PORT`.
   Variáveis: `DATABASE_URL`, `STUDIO_ADMIN_EMAIL`, `STUDIO_ADMIN_PASSWORD` (forte), `SECRET_KEY` (aleatória e fixa),
   `COOKIE_SECURE=1`, `TRUST_PROXY=1`, `PYTHON_VERSION=3.12.8`, `BASE_URL=https://seu-app.onrender.com`.
4. Abra o endereço do Render e entre. A conta só é criada se o banco estiver vazio.

Observações: no plano grátis do Render o site "dorme" após alguns minutos sem acesso (o primeiro acesso demora ~1 min);
os dados não se perdem porque estão no Supabase. Backups: painel do Supabase. E-mail de recuperação de senha:
`SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM` (sem SMTP, o link vai para o log do servidor).
Variáveis extras: `STUDIO_DATA_DIR` (pasta do SQLite local), `SECRET_KEY`.

## Regras de negócio
- Só `status = completed` entra no financeiro, pela **data de conclusão** (`completed_date`).
- Conclusão atômica (UPDATE condicional): um atendimento nunca é contabilizado duas vezes.
- Preço/nome/duração são copiados para o agendamento: alterar o procedimento não muda o histórico.
- Excluir procedimento com histórico apenas o arquiva. Cancelados permanecem no histórico sem faturar.

## Testes
    python -m pytest -q tests
