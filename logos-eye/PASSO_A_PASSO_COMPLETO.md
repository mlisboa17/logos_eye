🎯 PASSO A PASSO COMPLETO - SISTEMA DE CONFIRMAÇÃO LOGOS EYE
═══════════════════════════════════════════════════════════════

📋 ETAPA 1: CONFIGURAR BANCO DE DADOS (5 minutos)
═══════════════════════════════════════════════════════════════

1. Abra seu navegador
2. Vá em: https://app.supabase.com/projects
3. Clique no seu projeto Logos Eye
4. No menu lateral esquerdo, clique em "SQL Editor"
5. Clique em "+ New query" (botão verde)
6. Copie TODO o conteúdo do arquivo: SQL_COMPLETO_SUPABASE.sql
7. Cole no editor SQL
8. Clique em "Run" (ou pressione Ctrl+Enter)
9. Aguarde aparecer "Success. No rows returned"

✅ BANCO CONFIGURADO!

═══════════════════════════════════════════════════════════════
📋 ETAPA 2: VERIFICAR CONFIGURAÇÃO (1 minuto)
═══════════════════════════════════════════════════════════════

1. Abra terminal no VS Code
2. Navegue até a pasta do projeto:
   cd "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye"
   .\.venv\Scripts\Activate.ps1
   cd logos-eye

3. Execute o verificador:
   python examples/dashboard_confirmacao.py

4. Deve aparecer o dashboard com tabelas e dados

✅ SISTEMA VERIFICADO!

═══════════════════════════════════════════════════════════════
📋 ETAPA 3: TESTAR SISTEMA DE CONFIRMAÇÃO (2 minutos)
═══════════════════════════════════════════════════════════════

1. No mesmo terminal, execute:
   python examples/teste_confirmation_system.py

2. Deve mostrar:
   - ✅ Regras configuradas
   - ✅ Sistema funcionando
   - ✅ Testes de confirmação

✅ SISTEMA TESTADO!

═══════════════════════════════════════════════════════════════
📋 ETAPA 4: EXECUTAR BOT DO TELEGRAM (1 minuto)
═══════════════════════════════════════════════════════════════

1. No mesmo terminal, execute:
   python main.py

2. Deve aparecer:
   - 🤖 Bot iniciado
   - 📱 Conectado ao Telegram
   - ✅ Sistema de confirmação ativo

✅ BOT FUNCIONANDO!

═══════════════════════════════════════════════════════════════
📋 ETAPA 5: TESTAR NO TELEGRAM (3 minutos)
═══════════════════════════════════════════════════════════════

1. Abra o Telegram
2. Vá na conversa do seu bot Logos Eye
3. Envie uma foto de cartão de crédito
4. O sistema vai:
   - 📸 Processar a imagem
   - 🔍 Extrair dados (bandeira, valor, horário)
   - ❓ PERGUNTAR CONFIRMAÇÃO (novo comportamento!)
   - ⏳ Aguardar sua resposta

5. Você verá botões:
   - ✅ Confirmar
   - ❌ Rejeitar  
   - 🔧 Corrigir

6. Clique em uma opção
7. O sistema aprende e ajusta automaticamente!

✅ TESTE COMPLETO!

═══════════════════════════════════════════════════════════════
📊 ETAPA 6: MONITORAR APRENDIZADO (contínuo)
═══════════════════════════════════════════════════════════════

Execute quando quiser ver estatísticas:
python examples/dashboard_confirmacao.py

Mostra:
- 📊 Regras por campo
- ⏳ Confirmações pendentes
- 🧠 Estatísticas de aprendizado
- ⚡ Performance do sistema
- 📚 Histórico de interações

═══════════════════════════════════════════════════════════════
🎯 FUNCIONAMENTO DO SISTEMA
═══════════════════════════════════════════════════════════════

ANTES (sistema antigo):
Foto → Extração → Salvamento direto

AGORA (sistema novo):
Foto → Extração → CONFIRMAÇÃO OBRIGATÓRIA → Aprendizado → Salvamento

EVOLUÇÃO PROGRESSIVA:
1. ALWAYS_ASK: Sempre pergunta (início)
2. SELECTIVE_ASK: Pergunta só quando incerto (learning)
3. AUTO_PROCESS: Processa automaticamente (experiente)

APRENDIZADO:
- Cada confirmação/correção treina o sistema
- Taxa de sucesso melhora com o tempo
- Confiança aumenta automaticamente
- Menos perguntas desnecessárias

═══════════════════════════════════════════════════════════════
🔧 COMANDOS ÚTEIS
═══════════════════════════════════════════════════════════════

# Ativar ambiente e ir para pasta:
cd "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye"
.\.venv\Scripts\Activate.ps1
cd logos-eye

# Ver dashboard:
python examples/dashboard_confirmacao.py

# Testar sistema:
python examples/teste_confirmation_system.py

# Executar bot:
python main.py

# Ver SQL:
Get-Content SQL_COMPLETO_SUPABASE.sql

# Verificar configuração:
python examples/usar_framework_completo.py

═══════════════════════════════════════════════════════════════
🆘 RESOLUÇÃO DE PROBLEMAS
═══════════════════════════════════════════════════════════════

❌ Erro "Could not find the table":
   → Execute o SQL no Supabase primeiro

❌ Dashboard vazio:
   → Verifique se o SQL foi executado com sucesso

❌ Bot não responde:
   → Verifique token do Telegram no .env

❌ Erro de conexão:
   → Verifique credenciais Supabase no .env

❌ Sistema não aprende:
   → Use os botões de confirmação no Telegram

═══════════════════════════════════════════════════════════════
🎉 PRÓXIMOS PASSOS
═══════════════════════════════════════════════════════════════

1. Execute o SQL no Supabase
2. Rode: python examples/dashboard_confirmacao.py
3. Rode: python main.py
4. Teste no Telegram
5. Use os botões de confirmação
6. Acompanhe o aprendizado no dashboard

💡 O sistema vai ficar mais inteligente a cada uso!

═══════════════════════════════════════════════════════════════