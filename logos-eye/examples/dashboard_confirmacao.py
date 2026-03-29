#!/usr/bin/env python3
"""
🎯 DASHBOARD SISTEMA DE CONFIRMAÇÃO LOGOS EYE
Interface visual completa para monitorar o sistema
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from core.database import get_db
from core.logging import get_logger
import json
from datetime import datetime, timedelta

logger = get_logger(__name__)

class ConfirmationDashboard:
    def __init__(self):
        self.db = get_db()
        self.master_id = 8483312482
    
    def gerar_dashboard_completo(self):
        """
        Gera dashboard completo do sistema de confirmação
        """
        logger.info("🎯 DASHBOARD SISTEMA DE CONFIRMAÇÃO")
        logger.info("=" * 70)
        
        try:
            # Verificar se sistema está configurado
            if not self._sistema_configurado():
                self._mostrar_instrucoes_configuracao()
                return False
            
            # Gerar todas as seções do dashboard
            self._cabecalho_dashboard()
            self._secao_regras_configuracao()
            self._secao_confirmacoes_pendentes() 
            self._secao_estatisticas_aprendizado()
            self._secao_performance_sistema()
            self._secao_historico_interacoes()
            self._rodape_dashboard()
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Erro no dashboard: {e}")
            self._mostrar_instrucoes_configuracao()
            return False
    
    def _sistema_configurado(self):
        """Verifica se o sistema está configurado"""
        try:
            regras = self.db.table('confirmation_rules').select('count', count='exact').limit(0).execute()
            return True
        except:
            return False
    
    def _mostrar_instrucoes_configuracao(self):
        """Mostra instruções para configurar o sistema"""
        logger.info("⚠️  SISTEMA NÃO CONFIGURADO")
        logger.info("=" * 50)
        logger.info("📋 PASSOS PARA CONFIGURAR:")
        logger.info("1. Abra: https://app.supabase.com/projects")
        logger.info("2. Vá em SQL Editor")
        logger.info("3. Cole o conteúdo do arquivo: SQL_COMPLETO_SUPABASE.sql")
        logger.info("4. Execute o SQL")
        logger.info("5. Execute novamente este dashboard")
    
    def _cabecalho_dashboard(self):
        """Cabeçalho do dashboard"""
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        print(f"""
╔══════════════════════════════════════════════════════════════════════════════╗
║                    🎯 DASHBOARD LOGOS EYE - CONFIRMAÇÕES                     ║
║                                                                              ║
║  📅 Atualizado: {agora}                                    ║
║  👤 Master ID: {self.master_id}                                      ║
║  🔄 Status: Sistema Operacional                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
""")
    
    def _secao_regras_configuracao(self):
        """Seção de regras de confirmação"""
        logger.info("\n📋 REGRAS DE CONFIRMAÇÃO:")
        logger.info("=" * 50)
        
        try:
            regras = self.db.table('confirmation_rules').select('*').eq(
                'master_telegram_id', self.master_id
            ).order('field_type').execute()
            
            if regras.data:
                print("\n┌──────────────────┬─────────────────┬──────────────┬─────────────┬──────────┐")
                print("│ Campo            │ Nível           │ Confiança    │ Taxa Sucesso│ Interações│")
                print("├──────────────────┼─────────────────┼──────────────┼─────────────┼──────────┤")
                
                for regra in regras.data:
                    campo = regra['field_type'][:15].ljust(15)
                    nivel = regra['confirmation_level'][:14].ljust(14)
                    confianca = f"{regra['confidence_threshold']:.2f}".rjust(12)
                    taxa = f"{regra['success_rate']:.2f}".rjust(11)
                    interacoes = str(regra['total_interactions']).rjust(9)
                    
                    # Emoji baseado no nível
                    emoji = "🔴" if regra['confirmation_level'] == 'ALWAYS_ASK' else \
                           "🟡" if regra['confirmation_level'] == 'SELECTIVE_ASK' else "🟢"
                    
                    print(f"│ {emoji}{campo} │ {nivel} │ {confianca} │ {taxa} │ {interacoes} │")
                
                print("└──────────────────┴─────────────────┴──────────────┴─────────────┴──────────┘")
                
                # Resumo das regras
                total_regras = len(regras.data)
                sempre_perguntar = len([r for r in regras.data if r['confirmation_level'] == 'ALWAYS_ASK'])
                automaticas = len([r for r in regras.data if r['confirmation_level'] == 'AUTO_PROCESS'])
                
                logger.info(f"\n📊 RESUMO: {total_regras} regras | {sempre_perguntar} sempre pergunta | {automaticas} automáticas")
                
            else:
                logger.info("   ⚠️  Nenhuma regra configurada")
                
        except Exception as e:
            logger.error(f"   ❌ Erro ao buscar regras: {e}")
    
    def _secao_confirmacoes_pendentes(self):
        """Seção de confirmações pendentes"""
        logger.info("\n⏳ CONFIRMAÇÕES PENDENTES:")
        logger.info("=" * 50)
        
        try:
            pendentes = self.db.table('pending_confirmations').select(
                'id, telegram_user_id, extracted_fields, confidence_scores, created_at, expires_at'
            ).eq('master_telegram_id', self.master_id).eq(
                'status', 'PENDING'
            ).order('created_at', desc=True).limit(10).execute()
            
            if pendentes.data:
                for confirmacao in pendentes.data:
                    user_id = str(confirmacao['telegram_user_id'])[-6:]  # Últimos 6 dígitos
                    criada = datetime.fromisoformat(confirmacao['created_at'].replace('Z', '+00:00'))
                    expira = datetime.fromisoformat(confirmacao['expires_at'].replace('Z', '+00:00'))
                    
                    # Calcular tempo restante
                    agora = datetime.now(criada.tzinfo)
                    tempo_restante = expira - agora
                    
                    if tempo_restante.total_seconds() > 0:
                        minutos_restantes = int(tempo_restante.total_seconds() / 60)
                        status_tempo = f"⏱️  {minutos_restantes}min restantes"
                    else:
                        status_tempo = "⏰ EXPIRADA"
                    
                    logger.info(f"\n   🔔 Usuário: ...{user_id} | {status_tempo}")
                    
                    # Mostrar campos extraídos
                    if confirmacao['extracted_fields']:
                        logger.info("      📝 Dados extraídos:")
                        for campo, valor in confirmacao['extracted_fields'].items():
                            confianca = confirmacao['confidence_scores'].get(campo, 0) if confirmacao['confidence_scores'] else 0
                            emoji_conf = "🟢" if confianca > 0.9 else "🟡" if confianca > 0.7 else "🔴"
                            logger.info(f"         {emoji_conf} {campo}: {valor} ({confianca:.2f})")
                
                logger.info(f"\n📊 Total de confirmações pendentes: {len(pendentes.data)}")
                
            else:
                logger.info("   ✅ Nenhuma confirmação pendente")
                
        except Exception as e:
            logger.error(f"   ❌ Erro ao buscar pendentes: {e}")
    
    def _secao_estatisticas_aprendizado(self):
        """Seção de estatísticas de aprendizado"""
        logger.info("\n🧠 APRENDIZADO DO SISTEMA:")
        logger.info("=" * 50)
        
        try:
            # Buscar interações recentes (último mês)
            um_mes_atras = (datetime.now() - timedelta(days=30)).isoformat()
            
            interacoes = self.db.table('confirmation_interactions').select(
                'field_type, was_correct, action, created_at'
            ).eq('master_telegram_id', self.master_id).gte(
                'created_at', um_mes_atras
            ).execute()
            
            if interacoes.data:
                # Agrupar por campo
                stats_por_campo = {}
                for interacao in interacoes.data:
                    campo = interacao['field_type']
                    if campo not in stats_por_campo:
                        stats_por_campo[campo] = {
                            'total': 0, 'corretas': 0, 'confirmadas': 0, 'corrigidas': 0
                        }
                    
                    stats_por_campo[campo]['total'] += 1
                    if interacao['was_correct']:
                        stats_por_campo[campo]['corretas'] += 1
                    
                    if interacao['action'] == 'CONFIRMED':
                        stats_por_campo[campo]['confirmadas'] += 1
                    elif interacao['action'] == 'CORRECTED':
                        stats_por_campo[campo]['corrigidas'] += 1
                
                print("\n┌──────────────────┬─────────┬─────────┬──────────┬──────────┬────────────┐")
                print("│ Campo            │ Total   │ Corretas│ Confirm. │ Corrig.  │ Taxa Acerto│")
                print("├──────────────────┼─────────┼─────────┼──────────┼──────────┼────────────┤")
                
                for campo, stats in stats_por_campo.items():
                    campo_fmt = campo[:15].ljust(15)
                    total = str(stats['total']).rjust(7)
                    corretas = str(stats['corretas']).rjust(7)
                    confirmadas = str(stats['confirmadas']).rjust(8)
                    corrigidas = str(stats['corrigidas']).rjust(8)
                    
                    taxa_acerto = stats['corretas'] / stats['total'] if stats['total'] > 0 else 0
                    taxa_fmt = f"{taxa_acerto:.1%}".rjust(10)
                    
                    # Emoji baseado na taxa de acerto
                    emoji = "🎯" if taxa_acerto > 0.9 else "📈" if taxa_acerto > 0.7 else "📉"
                    
                    print(f"│ {emoji}{campo_fmt} │ {total} │ {corretas} │ {confirmadas} │ {corrigidas} │ {taxa_fmt} │")
                
                print("└──────────────────┴─────────┴─────────┴──────────┴──────────┴────────────┘")
                
                # Estatísticas gerais
                total_geral = sum(s['total'] for s in stats_por_campo.values())
                corretas_geral = sum(s['corretas'] for s in stats_por_campo.values())
                taxa_geral = corretas_geral / total_geral if total_geral > 0 else 0
                
                logger.info(f"\n📊 GERAL (últimos 30 dias): {total_geral} interações | Taxa de acerto: {taxa_geral:.1%}")
                
            else:
                logger.info("   📊 Ainda não há dados de aprendizado")
                
        except Exception as e:
            logger.error(f"   ❌ Erro nas estatísticas: {e}")
    
    def _secao_performance_sistema(self):
        """Seção de performance do sistema"""
        logger.info("\n⚡ PERFORMANCE DO SISTEMA:")
        logger.info("=" * 50)
        
        try:
            # Buscar estatísticas consolidadas
            stats = self.db.table('master_confirmation_stats').select('*').eq(
                'master_telegram_id', self.master_id
            ).execute()
            
            if stats.data:
                total_confirmacoes = sum(s['total_confirmations'] for s in stats.data)
                total_correcoes = sum(s['total_corrections'] for s in stats.data)
                
                # Tempo médio de resposta
                tempos_resposta = [s['avg_response_time'] for s in stats.data if s['avg_response_time'] > 0]
                tempo_medio = sum(tempos_resposta) / len(tempos_resposta) if tempos_resposta else 0
                
                logger.info(f"   📈 Total de confirmações processadas: {total_confirmacoes}")
                logger.info(f"   📝 Total de correções aplicadas: {total_correcoes}")
                logger.info(f"   ⏱️  Tempo médio de resposta: {tempo_medio:.1f} segundos")
                
                if total_confirmacoes > 0:
                    taxa_correcao = total_correcoes / total_confirmacoes
                    logger.info(f"   🎯 Taxa de correção: {taxa_correcao:.1%}")
                    
                    if taxa_correcao < 0.1:
                        logger.info("   🟢 Sistema com alta precisão!")
                    elif taxa_correcao < 0.3:
                        logger.info("   🟡 Sistema com precisão moderada")
                    else:
                        logger.info("   🔴 Sistema precisa de mais treinamento")
                
            else:
                logger.info("   📊 Estatísticas ainda não disponíveis")
                
        except Exception as e:
            logger.error(f"   ❌ Erro na performance: {e}")
    
    def _secao_historico_interacoes(self):
        """Seção de histórico de interações"""
        logger.info("\n📚 HISTÓRICO RECENTE:")
        logger.info("=" * 50)
        
        try:
            historico = self.db.table('confirmation_interactions').select(
                'field_type, action, was_correct, created_at'
            ).eq('master_telegram_id', self.master_id).order(
                'created_at', desc=True
            ).limit(5).execute()
            
            if historico.data:
                for interacao in historico.data:
                    quando = datetime.fromisoformat(interacao['created_at'].replace('Z', '+00:00'))
                    tempo_relativo = self._tempo_relativo(quando)
                    
                    # Emoji baseado na ação e resultado
                    if interacao['action'] == 'CONFIRMED' and interacao['was_correct']:
                        emoji = "✅"
                        status = "Confirmado (correto)"
                    elif interacao['action'] == 'CONFIRMED' and not interacao['was_correct']:
                        emoji = "❌"
                        status = "Confirmado (incorreto)"
                    elif interacao['action'] == 'CORRECTED':
                        emoji = "🔧"
                        status = "Corrigido"
                    else:
                        emoji = "❓"
                        status = interacao['action']
                    
                    logger.info(f"   {emoji} {interacao['field_type']}: {status} ({tempo_relativo})")
                
            else:
                logger.info("   📊 Nenhuma interação registrada ainda")
                
        except Exception as e:
            logger.error(f"   ❌ Erro no histórico: {e}")
    
    def _rodape_dashboard(self):
        """Rodapé do dashboard"""
        print(f"""
╔══════════════════════════════════════════════════════════════════════════════╗
║                              🎯 AÇÕES DISPONÍVEIS                           ║
║                                                                              ║
║  📊 Atualizar Dashboard: python examples/dashboard_confirmacao.py           ║
║  🧪 Testar Sistema: python examples/teste_confirmation_system.py            ║
║  🚀 Iniciar Bot: python main.py                                             ║
║  📋 Ver SQL: cat SQL_COMPLETO_SUPABASE.sql                                  ║
║                                                                              ║
║  💡 Sistema funcionando em modo de aprendizado progressivo!                 ║
╚══════════════════════════════════════════════════════════════════════════════╝
""")
    
    def _tempo_relativo(self, quando):
        """Converte datetime para tempo relativo"""
        agora = datetime.now(quando.tzinfo)
        diff = agora - quando
        
        if diff.days > 0:
            return f"{diff.days} dias atrás"
        elif diff.seconds > 3600:
            horas = diff.seconds // 3600
            return f"{horas} horas atrás"
        elif diff.seconds > 60:
            minutos = diff.seconds // 60
            return f"{minutos} minutos atrás"
        else:
            return "agora mesmo"

def main():
    """Função principal"""
    dashboard = ConfirmationDashboard()
    
    # Gerar dashboard completo
    sucesso = dashboard.gerar_dashboard_completo()
    
    if sucesso:
        logger.info("\n🎉 Dashboard gerado com sucesso!")
        logger.info("💡 Execute novamente para atualizar os dados")
    else:
        logger.info("\n⚠️  Configure o sistema primeiro!")

if __name__ == "__main__":
    main()