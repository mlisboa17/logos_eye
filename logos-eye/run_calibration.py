# run_calibration.py
"""
Script de Calibração Local — Teste do Logos Eye sem Telegram real.

Simula o envio de uma imagem pelo frentista e processa via PipelineService
para testar o Modo de Calibração Master localmente.

Uso:
    python run_calibration.py caminho/para/imagem.jpg
    
    # Para testar com funcionários do Posto Real:
    python run_calibration.py data/fechamentos/teste.jpg --posto-real
    
    # Para modo master (força perguntas pro gestor):
    python run_calibration.py teste.jpg --modo-master
"""
import asyncio
import sys
from pathlib import Path
from typing import Optional

from core.config import settings
from core.logging import get_logger
from models.employees import Employee
from models.transactions import ClosingSession, TransactionStatus
from services.pipeline_service import PipelineService
from services.vision.ocr_service import OCRService
from services.vision.extraction_service import ExtractionService
from services.accounting_service import AccountingService
from services.employee_service import EmployeeService
from services.master_mode import master_mode_service

logger = get_logger(__name__)


def criar_funcionarios_posto_real() -> list[Employee]:
    """Cria lista de funcionários do Posto Real para teste."""
    return [
        Employee(
            id=1,
            company_id="posto_real",
            primeiro_nome="João",
            nome_completo="João Silva Santos",
            apelidos=["João", "Joãozinho", "JS"],
            cargo="Frentista",
            ativo=True,
            telegram_id=None
        ),
        Employee(
            id=2,
            company_id="posto_real",
            primeiro_nome="Maria",
            nome_completo="Maria Oliveira Costa", 
            apelidos=["Maria", "Mari", "MC"],
            cargo="Frentista",
            ativo=True,
            telegram_id=None
        ),
        Employee(
            id=3,
            company_id="posto_real",
            primeiro_nome="Carlos",
            nome_completo="Carlos Eduardo Lima",
            apelidos=["Carlos", "Carlinhos", "Cadú"],
            cargo="Gerente",
            ativo=True,
            telegram_id=12345678  # ID do Master para teste
        ),
        Employee(
            id=4,
            company_id="posto_real",
            primeiro_nome="Ana",
            nome_completo="Ana Beatriz Ferreira",
            apelidos=["Ana", "Bia", "Aninha"],
            cargo="Frentista",
            ativo=True,
            telegram_id=None
        ),
        Employee(
            id=5,
            company_id="posto_real", 
            primeiro_nome="Roberto",
            nome_completo="Roberto Souza Mendes",
            apelidos=["Roberto", "Beto", "Rob"],
            cargo="Frentista",
            ativo=True,
            telegram_id=None
        )
    ]


async def setup_services() -> PipelineService:
    """Inicializa todos os serviços necessários."""
    logger.info("🔧 Inicializando serviços...")
    
    # Serviços base
    ocr_service = OCRService()
    extraction_service = ExtractionService()
    accounting_service = AccountingService()
    
    # EmployeeService com dados do Posto Real
    employee_service = EmployeeService()
    funcionarios = criar_funcionarios_posto_real()
    
    # Simula carregamento dos funcionários
    for emp in funcionarios:
        await employee_service._salvar_funcionario(emp)
    
    logger.info(f"✅ {len(funcionarios)} funcionários carregados")
    
    # Pipeline principal
    pipeline = PipelineService(
        ocr_service=ocr_service,
        extraction_service=extraction_service,
        accounting_service=accounting_service,
        employee_service=employee_service
    )
    
    logger.info("✅ Pipeline configurado")
    return pipeline


async def processar_imagem_calibracao(
    pipeline: PipelineService,
    caminho_imagem: str,
    modo_master: bool = False,
    frentista_nome: str = "Frentista Teste"
) -> None:
    """
    Processa uma imagem em modo de calibração.
    
    Args:
        pipeline: Instância do PipelineService
        caminho_imagem: Path para a imagem de teste
        modo_master: Se True, ativa modo master (redireciona perguntas)
        frentista_nome: Nome do frentista simulado
    """
    
    # Simula dados de uma sessão Telegram
    session_id = "calibracao_" + str(hash(caminho_imagem))[:8]
    company_id = "posto_real"
    frentista_id = 987654321  # ID fake do frentista
    
    # Configura modo master se solicitado
    if modo_master:
        master_mode_service.ativar_modo_calibracao(
            master_id=12345678,  # Carlos do exemplo
            company_id=company_id
        )
        logger.info("🎯 Modo Master ativado - perguntas serão direcionadas ao gestor")
    
    logger.info(f"📷 Processando imagem: {caminho_imagem}")
    logger.info(f"📋 Session: {session_id}")
    logger.info(f"🏢 Posto: {company_id}")
    logger.info(f"👤 Frentista: {frentista_nome} (ID: {frentista_id})")
    
    try:
        # Lê a imagem
        with open(caminho_imagem, "rb") as f:
            img_bytes = f.read()
        
        # Processa via pipeline
        resultado = pipeline.processar_imagem(
            img_bytes=img_bytes,
            session_id=session_id,
            company_id=company_id,
            frentista_id=frentista_id,
            frentista_nome=frentista_nome
        )
        
        # Exibe resultados
        print("\n" + "="*60)
        print("📊 RESULTADO DA CALIBRAÇÃO")
        print("="*60)
        
        print(f"✅ Confiança média OCR: {resultado.confianca_media_ocr:.1%}")
        
        if resultado.fechamento_caixa:
            fc = resultado.fechamento_caixa
            print(f"📅 Data: {fc.data}")
            print(f"👤 Responsável: {fc.responsavel or 'Não identificado'}")
            print(f"💰 Total Vendas: R$ {fc.total_vendas:.2f}" if fc.total_vendas else "💰 Total Vendas: Não detectado")
            print(f"🧾 Total Prestado: R$ {fc.total_prestado:.2f}" if fc.total_prestado else "🧾 Total Prestado: Não detectado")
            
            if resultado.tem_divergencia:
                print(f"⚠️  DIVERGÊNCIA: R$ {resultado.divergencia_brl:.2f}")
        
        print(f"\n💳 Cartões detectados: {len(resultado.cartoes_pos)}")
        for i, cartao in enumerate(resultado.cartoes_pos, 1):
            status = "✅" if cartao.status == TransactionStatus.CONFIRMADO else "⏳"
            conf_min = min(cartao.confianca.values(), default=0.0) 
            print(f"  {status} {i}. {cartao.bandeira} - R$ {cartao.valor_brl:.2f} (conf: {conf_min:.1%})")
        
        print(f"\n📝 Notas/Despesas: {len(resultado.notas_caixa)}")
        for nota in resultado.notas_caixa:
            print(f"  • R$ {nota.valor_brl:.2f} - {nota.codigo_conta or 'sem código'}")
        
        print(f"\n🧑‍🤝‍🧑 Funcionários identificados: {len(resultado.funcionarios)}")
        for func_result in resultado.funcionarios:
            if func_result.identificado:
                print(f"  ✅ {func_result.funcionario.nome_completo} (Ref: {func_result.ref})")
        
        print(f"\n❓ Perguntas de ambiguidade: {len(resultado.perguntas)}")
        for i, pergunta in enumerate(resultado.perguntas, 1):
            print(f"  {i}. {pergunta.campo_alvo}: {pergunta.pergunta_texto[:50]}...")
            
            # Simula redirecionamento Master Mode
            if modo_master:
                print(f"      🎯 [MODO MASTER] → Pergunta enviada ao gestor (ID: {master_mode_service.master_id})")
        
        if resultado.avisos:
            print(f"\n⚠️  Avisos ({len(resultado.avisos)}):")
            for aviso in resultado.avisos:
                print(f"  • {aviso}")
        
        if resultado.campos_closeup:
            print(f"\n🔍 Campos borrados (precisam close-up): {', '.join(resultado.campos_closeup)}")
        
        print("\n" + "="*60)
        
        # Simula resumo como seria enviado no Telegram
        print("\n📱 RESUMO TELEGRAM:")
        print(resultado.resumo_markdown())
        
    except FileNotFoundError:
        logger.error("❌ Arquivo não encontrado: %s", caminho_imagem)
        return
    except Exception as e:
        logger.error("❌ Erro ao processar imagem: %s", e)
        raise


async def main():
    """Função principal do script."""
    if len(sys.argv) < 2:
        print("Uso: python run_calibration.py <caminho_imagem> [--modo-master] [--posto-real]")
        print("\nExemplos:")
        print("  python run_calibration.py data/fechamentos/teste.jpg")
        print("  python run_calibration.py teste.jpg --modo-master")
        return
    
    caminho_imagem = sys.argv[1]
    modo_master = "--modo-master" in sys.argv
    posto_real = "--posto-real" in sys.argv
    
    # Valida se arquivo existe
    if not Path(caminho_imagem).exists():
        print(f"❌ Arquivo não encontrado: {caminho_imagem}")
        return
    
    try:
        # Setup
        pipeline = await setup_services()
        
        frentista_nome = "João Silva" if posto_real else "Frentista Teste"
        
        # Processa
        await processar_imagem_calibracao(
            pipeline=pipeline,
            caminho_imagem=caminho_imagem, 
            modo_master=modo_master,
            frentista_nome=frentista_nome
        )
        
        print(f"\n🎉 Calibração concluída!")
        
        if modo_master:
            print("\n💡 PRÓXIMOS PASSOS (Modo Master):")
            print("1. Gestor recebe perguntas no Telegram")
            print("2. Gestor responde ou corrige via bot")
            print("3. Sistema aprende e melhora precisão")
        else:
            print("\n💡 PRÓXIMOS PASSOS:")
            print("1. Active o --modo-master para testar redirecionamento")
            print("2. Use imagens reais de fechamento para validar")
            print("3. Teste com diferentes funcionários do posto")
        
    except Exception as e:
        logger.error("❌ Falha na calibração: %s", e)
        raise


if __name__ == "__main__":
    asyncio.run(main())