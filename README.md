# Studio RB — Agenda e Financeiro (v2)

Sistema privado de gestão para a proprietária do Studio RB. A aplicação usa Node.js 20+, Express e PostgreSQL. Os dados de negócio são persistidos no PostgreSQL; as sessões também usam armazenamento PostgreSQL.

## Funcionalidades incluídas

- Login privado configurado por variáveis de ambiente, hash de senha scrypt, limitação de tentativas e sessão HTTP-only.
- Dashboard com pendentes, confirmados, atendimentos do dia, total mensal e próximos agendamentos.
- Agenda mensal com criação, edição, consulta e cancelamento preservando o registro.
- Status pendente, confirmado, concluído e cancelado.
- Cadastro e edição de procedimentos com descrição, URL de imagem, preço, manutenção, duração, duração de manutenção e ativação/desativação.
- Cadastro de clientes e vínculo automático ao agendamento quando há telefone.
- Financeiro mensal, trimestral e anual. O período usa a data de conclusão no fuso `America/Sao_Paulo`; o valor contabilizado é o valor recebido registrado no atendimento concluído.
- Snapshot do nome do procedimento e do preço no agendamento: alterações futuras no catálogo não reescrevem atendimentos anteriores.
- Valores monetários armazenados em centavos.

## Configuração local

1. Instale Node.js 20+ e tenha um PostgreSQL disponível.
2. Copie `.env.example` para `.env` e configure `DATABASE_URL`, `SESSION_SECRET`, `OWNER_USERNAME`, `OWNER_PASSWORD_HASH` e `COOKIE_SECURE`.
3. Gere o hash de senha com `node hash-password.js "uma-senha-forte-com-10-ou-mais"` e copie o resultado para `OWNER_PASSWORD_HASH`.
4. Execute `npm install`.
5. Execute `npm start` e acesse `/login`.

Na primeira inicialização, as tabelas e migrações compatíveis com a estrutura anterior são criadas/aplicadas automaticamente.

## Publicação no Render

- Crie um serviço Web Node e um PostgreSQL persistente.
- Configure `DATABASE_URL` com a URL interna do banco quando disponíveis no mesmo workspace/região.
- Configure `SESSION_SECRET` com valor aleatório forte, `OWNER_USERNAME`, `OWNER_PASSWORD_HASH`, `COOKIE_SECURE=true` e `NODE_ENV=production`.
- Build command: `npm install`.
- Start command: `npm start`.
- Não publique `.env`, senhas, hashes ou URLs privadas do banco.

## Verificações

Execute `npm run check` para validar a sintaxe dos arquivos JavaScript.

## Limitações que ainda exigem configuração/implementação

- A recuperação de senha por e-mail não está ativada: requer provedor de e-mail e fluxo de token de redefinição. Não há botão de recuperação falso na tela.
- A imagem do procedimento é cadastrada por URL HTTPS; upload direto de arquivo requer armazenamento de objetos (por exemplo, S3/Cloudinary) e configuração das credenciais.
- O projeto não foi conectado ao banco de produção nem teve testes de ponta a ponta executados neste ambiente. Antes de publicar, valide com um banco PostgreSQL de homologação e faça backup da base anterior.
- O histórico de alterações administrativas detalhado/auditoria por campo ainda não foi implementado.

## Segurança operacional

Use HTTPS, segredo de sessão aleatório, credenciais fora do repositório e backups automáticos do PostgreSQL. A autenticação atual é de uma única proprietária, conforme o escopo inicial.
