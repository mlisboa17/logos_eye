#!/usr/bin/env python3
"""
🚀 MELHOR OPÇÃO: Configurador usando Supabase CLI
Este script instala e configura tudo automaticamente!
"""
import subprocess
import sys
import os
import json
from pathlib import Path

sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from core.logging import get_logger

logger = get_logger(__name__)

def verificar_supabase_cli():
    """
    Verifica se o Supabase CLI está instalado
    """
    try:
        result = subprocess.run(['supabase', '--version'], 
                              capture_output=True, text=True, check=True)
        logger.info(f"✅ Supabase CLI encontrado: {result.stdout.strip()}")
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        logger.info("❌ Supabase CLI não encontrado")
        return False

def instalar_supabase_cli():
    """
    Instala o Supabase CLI usando npm
    """
    logger.info("📦 Instalando Supabase CLI...")
    
    try:
        # Verificar se npm existe
        subprocess.run(['npm', '--version'], 
                      capture_output=True, text=True, check=True)
        logger.info("✅ NPM encontrado")
    except:
        logger.error("❌ NPM não encontrado. Instale Node.js primeiro!")
        logger.info("   Download: https://nodejs.org/")
        return False
    
    try:
        # Instalar Supabase CLI globalmente
        logger.info("⏳ Instalando supabase CLI via npm...")
        result = subprocess.run(
            ['npm', 'install', '-g', 'supabase'],
            capture_output=True, text=True, check=True
        )
        logger.info("✅ Supabase CLI instalado com sucesso!")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ Erro na instalação: {e}")
        return False

def configurar_projeto_local():
    """
    Configura projeto Supabase local para migrations
    """
    logger.info("🔧 Configurando projeto local...")
    
    # Criar diretório supabase se não existir
    supabase_dir = Path("supabase")
    if not supabase_dir.exists():
        try:
            result = subprocess.run(
                ['supabase', 'init'],
                capture_output=True, text=True, check=True,
                cwd=Path.cwd()
            )
            logger.info("✅ Projeto Supabase inicializado")
        except subprocess.CalledProcessError as e:
            logger.error(f"❌ Erro ao inicializar: {e}")
            return False
    else:
        logger.info("✅ Projeto Supabase já existe")
    
    return True

def criar_migration_via_cli():
    """
    Cria a migration usando o Supabase CLI
    """
    logger.info("📝 Criando migration via CLI...")
    
    try:
        # Ler o conteúdo da migration existente
        migration_file = Path("database/migrations/004_confirmation_system.sql")
        
        if not migration_file.exists():
            logger.error("❌ Arquivo de migration não encontrado!")
            return False
        
        sql_content = migration_file.read_text(encoding='utf-8')
        logger.info(f"📖 Lendo migration: {len(sql_content)} caracteres")
        
        # Criar nova migration com nome timestamp
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        migration_name = f"{timestamp}_confirmation_system"
        
        result = subprocess.run(
            ['supabase', 'migration', 'new', migration_name],
            capture_output=True, text=True, check=True
        )
        logger.info("✅ Nova migration criada")
        
        # Encontrar o arquivo criado
        supabase_migrations = Path("supabase/migrations")
        migration_files = list(supabase_migrations.glob(f"*{migration_name}.sql"))
        
        if migration_files:
            new_migration_file = migration_files[0]
            # Escrever o conteúdo da migration
            new_migration_file.write_text(sql_content, encoding='utf-8')
            logger.info(f"📝 Conteúdo copiado para: {new_migration_file}")
            return True
        else:
            logger.error("❌ Arquivo de migration não encontrado após criação")
            return False
            
    except Exception as e:
        logger.error(f"❌ Erro ao criar migration: {e}")
        return False

def aplicar_migration_remota():
    """
    Aplica a migration no banco remoto do Supabase
    """
    logger.info("🚀 Aplicando migration no banco remoto...")
    
    # Verificar variáveis de ambiente
    from core.config import settings
    
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_KEY:
        logger.error("❌ Configurações do Supabase não encontradas no .env")
        return False
    
    try:
        # Extrair project_id da URL
        project_id = settings.SUPABASE_URL.replace('https://', '').replace('.supabase.co', '')
        logger.info(f"🎯 Project ID: {project_id}")
        
        # Login (se necessário)
        logger.info("🔐 Verificando autenticação...")
        
        # Aplicar migration usando db push
        logger.info("⚡ Aplicando migrations...")
        
        # Configurar link para o projeto remoto
        result = subprocess.run([
            'supabase', 'link', 
            '--project-ref', project_id
        ], capture_output=True, text=True)
        
        if result.returncode == 0:
            logger.info("✅ Projeto linkado")
        else:
            logger.info(f"ℹ️  Link: {result.stderr}")
        
        # Aplicar migrations
        result = subprocess.run([
            'supabase', 'db', 'push'
        ], capture_output=True, text=True)
        
        if result.returncode == 0:
            logger.info("🎉 Migrations aplicadas com sucesso!")
            logger.info(result.stdout)
            return True
        else:
            logger.error(f"❌ Erro ao aplicar migrations: {result.stderr}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Erro na aplicação remota: {e}")
        return False

def metodo_alternativo_simples():
    """
    Método alternativo usando apenas o conector Python
    """
    logger.info("\n🔄 MÉTODO ALTERNATIVO: Configuração via Python")
    
    from core.database import get_db
    
    db = get_db()
    
    # Como não podemos executar DDL via REST API,
    # vamos configurar o que conseguimos e orientar o usuário
    
    logger.info("\n📋 INSTRUÇÕES PARA CRIAR AS TABELAS:")
    logger.info("=" * 50)
    logger.info("1. Abra: https://app.supabase.com/projects")
    logger.info("2. Selecione seu projeto")
    logger.info("3. Vá em 'SQL Editor' (lado esquerdo)")
    logger.info("4. Clique em '+ New query'")
    logger.info("5. Cole o código do arquivo: database/migrations/004_confirmation_system.sql")
    logger.info("6. Clique em 'Run' (Ctrl+Enter)")
    
    logger.info("\n💡 DEPOIS DE EXECUTAR O SQL:")
    logger.info("   Execute: python examples/configurar_sistema_completo.py")
    logger.info("   Para configurar as regras iniciais")
    
    # Ler e exibir o conteúdo da migration para facilitar
    try:
        migration_file = Path("database/migrations/004_confirmation_system.sql")
        if migration_file.exists():
            logger.info(f"\n📄 CONTEÚDO DO ARQUIVO ({migration_file}):")
            logger.info("-" * 50)
            content = migration_file.read_text(encoding='utf-8')
            logger.info(content)
            logger.info("-" * 50)
            logger.info("👆 COPIE TODO O CÓDIGO ACIMA 👆")
    except Exception as e:
        logger.error(f"❌ Erro ao ler migration: {e}")
    
    return True

if __name__ == "__main__":
    logger.info("🎯 CONFIGURADOR AUTOMÁTICO AVANÇADO")
    logger.info("=" * 50)
    logger.info("Este script vai configurar tudo automaticamente!")
    logger.info("=" * 50)
    
    # Verificar se CLI está disponível
    if verificar_supabase_cli():
        logger.info("\n🚀 Usando Supabase CLI (método recomendado)")
        
        # Configurar projeto local
        if configurar_projeto_local():
            # Criar migration
            if criar_migration_via_cli():
                # Aplicar no remoto
                aplicar_migration_remota()
    
    else:
        logger.info("\n🤷 Supabase CLI não encontrado")
        
        # Perguntar se quer instalar
        resposta = input("Deseja instalar o Supabase CLI? (s/n): ").lower()
        
        if resposta in ['s', 'sim', 'y', 'yes']:
            if instalar_supabase_cli():
                # Tentar novamente após instalação
                if verificar_supabase_cli():
                    logger.info("🔄 Reiniciando com CLI instalado...")
                    # Recursão controlada
                    if configurar_projeto_local():
                        if criar_migration_via_cli():
                            aplicar_migration_remota()
        
        # Método alternativo sempre disponível
        metodo_alternativo_simples()
    
    logger.info("\n🎯 FINALIZANDO...")
    logger.info("Se as tabelas foram criadas, execute:")
    logger.info("python examples/configurar_sistema_completo.py")