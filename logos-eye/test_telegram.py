#!/usr/bin/env python3
"""
Teste de envio de mensagem via Telegram Bot API
"""
import asyncio
import httpx
from core.config import settings

async def test_send_message():
    """Testa envio de mensagem para o Master via bot"""
    bot_token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.MASTER_TELEGRAM_ID
    
    message = f"""🤖 TESTE DO LOGOS EYE

🎯 **RESULTADO DO PROCESSAMENTO**

📸 **Sua imagem foi processada:**
• Tamanho: 162KB (1280×976px)
• OCR: 43 blocos extraídos (67% confiança)
• Contingência: 13 campos borrados detectados

📊 **Análise financeira:**
• Cartões: 0 transações
• Notas: 0 valores  
• Espécie: R$ 0,00
• Responsável: [LLUDA] (campo borrado)

⚠️ **Observação:** Imagem com qualidade comprometida
🔧 **Sistema:** EasyOCR + Cascata de IAs funcionando

✅ **Bot operacional!** Envie nova foto para testar."""
    
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    
    data = {
        "chat_id": chat_id,
        "text": message
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=data)
            
        if response.status_code == 200:
            print("✅ Mensagem enviada com sucesso!")
            print(f"📱 Enviada para chat_id: {chat_id}")
            return True
        else:
            print(f"❌ Erro ao enviar: {response.status_code}")
            print(f"Resposta: {response.text}")
            return False
            
    except Exception as e:
        print(f"❌ Erro de conexão: {e}")
        return False

if __name__ == "__main__":
    asyncio.run(test_send_message())