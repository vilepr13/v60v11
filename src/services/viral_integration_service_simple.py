# services/viral_integration_service_simple.py
"""VIRAL IMAGE FINDER - ARQV30 Enhanced v3.0 - VERSÃO SIMPLIFICADA
Módulo para buscar imagens virais no Google Imagens de Instagram/Facebook/YouTube
Versão simplificada e funcional baseada na versão antiga
"""
import os
import re
import json
import time
import asyncio
import logging
import hashlib
from datetime import datetime
from typing import List, Dict, Optional
from urllib.parse import urlparse

# Imports assíncronos
try:
    import aiohttp
    HAS_ASYNC_DEPS = True
except ImportError:
    import requests
    HAS_ASYNC_DEPS = False

logger = logging.getLogger(__name__)

class ViralIntegrationService:
    def __init__(self, config: Dict):
        self.config = config
        self.api_keys = self._load_api_keys()
        self.failed_apis = set()
        self._ensure_directories()
        
    def _load_api_keys(self) -> Dict:
        """Carrega chaves de API do config"""
        return {
            'serper': [
                self.config.get('serper_api_key'),
                self.config.get('serper_api_key_1'),
                self.config.get('serper_api_key_2'),
                self.config.get('serper_api_key_3')
            ],
            'google_search': self.config.get('google_search_key'),
            'google_cse_id': self.config.get('google_cse_id'),
            'youtube_api': self.config.get('youtube_api_key')
        }
    
    def _ensure_directories(self):
        """Garante que todos os diretórios necessários existam"""
        dirs_to_create = [
            self.config.get('images_dir', 'downloaded_images'),
            self.config.get('viral_images_dir', 'viral_images_data'),
            self.config.get('screenshots_dir', 'screenshots')
        ]
        for directory in dirs_to_create:
            try:
                os.makedirs(directory, exist_ok=True)
                logger.info(f"✅ Diretório criado/verificado: {directory}")
            except Exception as e:
                logger.error(f"❌ Erro ao criar diretório {directory}: {e}")

    async def search_images(self, query: str) -> List[Dict]:
        """Busca imagens usando múltiplos provedores - VERSÃO SIMPLIFICADA"""
        all_results = []
        
        # Simplificar query
        clean_query = self._clean_query(query)
        
        # Queries mais simples e eficazes
        queries = [
            f'{clean_query} site:instagram.com',
            f'{clean_query} site:facebook.com', 
            f'{clean_query} site:youtube.com',
            f'{clean_query} instagram',
            f'{clean_query} facebook',
            f'{clean_query} youtube'
        ]
        
        for q in queries[:4]:  # Limitar a 4 queries
            logger.info(f"🔍 Buscando: {q}")
            try:
                results = await self._search_serper_simple(q)
                all_results.extend(results)
                logger.info(f"📊 Encontrados {len(results)} resultados para: {q}")
                await asyncio.sleep(1)  # Rate limiting
            except Exception as e:
                logger.error(f"❌ Erro na busca para '{q}': {e}")
        
        # Processar e baixar imagens
        processed_results = []
        for result in all_results[:20]:  # Limitar a 20 resultados
            try:
                processed = await self._process_and_download_image(result)
                if processed:
                    processed_results.append(processed)
            except Exception as e:
                logger.error(f"❌ Erro processando resultado: {e}")
        
        logger.info(f"🎯 Total de imagens processadas: {len(processed_results)}")
        return processed_results

    def _clean_query(self, query: str) -> str:
        """Limpa e simplifica query"""
        # Remove duplicatas de palavras
        words = query.split()
        seen = set()
        clean_words = []
        for word in words:
            word_lower = word.lower()
            if word_lower not in seen:
                seen.add(word_lower)
                clean_words.append(word)
        
        # Limita tamanho da query
        clean_query = " ".join(clean_words)
        if len(clean_query) > 80:  # Limite menor
            clean_query = " ".join(clean_words[:5])  # Primeiras 5 palavras
        
        return clean_query

    async def _search_serper_simple(self, query: str) -> List[Dict]:
        """Busca simples usando Serper - APENAS IMAGENS"""
        if not self.api_keys.get('serper'):
            return []
        
        url = "https://google.serper.dev/images"
        payload = {
            "q": query,
            "num": 15,
            "safe": "off",
            "gl": "br",
            "hl": "pt-br",
            "imgSize": "large",
            "imgType": "photo"
        }
        
        # Usar primeira API disponível
        api_keys = [k for k in self.api_keys['serper'] if k]
        if not api_keys:
            return []
            
        headers = {
            'X-API-KEY': api_keys[0],
            'Content-Type': 'application/json'
        }
        
        try:
            if HAS_ASYNC_DEPS:
                timeout = aiohttp.ClientTimeout(total=15)
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.post(url, headers=headers, json=payload) as response:
                        if response.status == 200:
                            data = await response.json()
                            return self._parse_serper_results(data)
                        else:
                            logger.warning(f"⚠️ Serper retornou status {response.status}")
                            return []
            else:
                response = requests.post(url, headers=headers, json=payload, timeout=15)
                if response.status_code == 200:
                    data = response.json()
                    return self._parse_serper_results(data)
                else:
                    logger.warning(f"⚠️ Serper retornou status {response.status_code}")
                    return []
        except Exception as e:
            logger.error(f"❌ Erro na busca Serper: {e}")
            return []

    def _parse_serper_results(self, data: Dict) -> List[Dict]:
        """Parse dos resultados do Serper"""
        results = []
        images = data.get('images', [])
        
        for img in images:
            try:
                image_url = img.get('imageUrl')
                source_url = img.get('link', '')
                title = img.get('title', '')
                
                if image_url and self._is_valid_social_url(source_url):
                    results.append({
                        'image_url': image_url,
                        'source_url': source_url,
                        'title': title,
                        'platform': self._detect_platform(source_url),
                        'width': img.get('imageWidth', 0),
                        'height': img.get('imageHeight', 0)
                    })
            except Exception as e:
                logger.error(f"❌ Erro parsing resultado: {e}")
                
        return results

    def _is_valid_social_url(self, url: str) -> bool:
        """Verifica se é uma URL válida de rede social"""
        if not url:
            return False
            
        social_patterns = [
            r'instagram\.com/p/',
            r'instagram\.com/reel/',
            r'facebook\.com/.*/(posts|photos)/',
            r'youtube\.com/watch',
            r'youtu\.be/'
        ]
        
        return any(re.search(pattern, url, re.IGNORECASE) for pattern in social_patterns)

    def _detect_platform(self, url: str) -> str:
        """Detecta a plataforma da URL"""
        if 'instagram.com' in url:
            return 'instagram'
        elif 'facebook.com' in url:
            return 'facebook'
        elif 'youtube.com' in url or 'youtu.be' in url:
            return 'youtube'
        else:
            return 'unknown'

    async def _process_and_download_image(self, result: Dict) -> Optional[Dict]:
        """Processa e baixa uma imagem"""
        try:
            image_url = result.get('image_url')
            source_url = result.get('source_url', '')
            platform = result.get('platform', 'unknown')
            
            if not image_url:
                return None
            
            # Baixar imagem
            downloaded_path = await self._download_image(image_url, platform)
            if not downloaded_path:
                return None
            
            # Criar resultado processado
            processed_result = {
                'image_url': image_url,
                'local_path': downloaded_path,
                'source_url': source_url,
                'platform': platform,
                'title': result.get('title', ''),
                'width': result.get('width', 0),
                'height': result.get('height', 0),
                'downloaded_at': datetime.now().isoformat(),
                'engagement_score': self._calculate_engagement_score(result),
                'quality_score': self._calculate_quality_score(result)
            }
            
            logger.info(f"✅ Imagem processada: {platform} - {downloaded_path}")
            return processed_result
            
        except Exception as e:
            logger.error(f"❌ Erro processando imagem: {e}")
            return None

    async def _download_image(self, image_url: str, platform: str) -> Optional[str]:
        """Baixa uma imagem real"""
        try:
            # Gerar nome único
            url_hash = hashlib.md5(image_url.encode()).hexdigest()[:8]
            timestamp = int(time.time())
            
            # Detectar extensão
            extension = 'jpg'
            if '.png' in image_url.lower():
                extension = 'png'
            elif '.webp' in image_url.lower():
                extension = 'webp'
            
            filename = f"{platform}_{url_hash}_{timestamp}.{extension}"
            filepath = os.path.join(self.config.get('images_dir', 'downloaded_images'), filename)
            
            # Headers para simular navegador
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
                'Accept': 'image/webp,image/apng,image/*,*/*;q=0.8',
                'Referer': 'https://www.google.com/'
            }
            
            if HAS_ASYNC_DEPS:
                timeout = aiohttp.ClientTimeout(total=30)
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.get(image_url, headers=headers) as response:
                        if response.status == 200:
                            content = await response.read()
                            
                            # Verificar se é uma imagem válida
                            if len(content) > 1000 and content[:4] in [b'\xff\xd8\xff', b'\x89PNG', b'RIFF', b'GIF8']:
                                with open(filepath, 'wb') as f:
                                    f.write(content)
                                
                                logger.info(f"✅ Imagem baixada: {filename} ({len(content)} bytes)")
                                return filepath
                            else:
                                logger.warning(f"⚠️ Conteúdo não é uma imagem válida: {image_url}")
                                return None
            else:
                response = requests.get(image_url, headers=headers, timeout=30)
                if response.status_code == 200:
                    content = response.content
                    
                    if len(content) > 1000 and content[:4] in [b'\xff\xd8\xff', b'\x89PNG', b'RIFF', b'GIF8']:
                        with open(filepath, 'wb') as f:
                            f.write(content)
                        
                        logger.info(f"✅ Imagem baixada: {filename} ({len(content)} bytes)")
                        return filepath
                    else:
                        logger.warning(f"⚠️ Conteúdo não é uma imagem válida: {image_url}")
                        return None
                        
        except Exception as e:
            logger.error(f"❌ Erro no download da imagem {image_url}: {e}")
            return None
        
        return None

    def _calculate_engagement_score(self, result: Dict) -> int:
        """Calcula score de engajamento baseado em heurísticas"""
        score = 50  # Base score
        
        # Bonus por plataforma
        platform = result.get('platform', '')
        if platform == 'instagram':
            score += 20
        elif platform == 'facebook':
            score += 15
        elif platform == 'youtube':
            score += 25
        
        # Bonus por tamanho da imagem
        width = result.get('width', 0)
        height = result.get('height', 0)
        if width > 800 and height > 600:
            score += 15
        
        return min(score, 100)

    def _calculate_quality_score(self, result: Dict) -> int:
        """Calcula score de qualidade"""
        score = 60  # Base score
        
        # Bonus por resolução
        width = result.get('width', 0)
        height = result.get('height', 0)
        if width > 1000 and height > 800:
            score += 20
        elif width > 600 and height > 400:
            score += 10
        
        # Bonus por título relevante
        title = result.get('title', '').lower()
        relevant_keywords = ['curso', 'aula', 'tutorial', 'dicas', 'aprenda']
        if any(keyword in title for keyword in relevant_keywords):
            score += 15
        
        return min(score, 100)

    async def generate_report(self, results: List[Dict]) -> Dict:
        """Gera relatório dos resultados"""
        if not results:
            return {
                "search_completed_at": datetime.now().isoformat(),
                "total_images_found": 0,
                "total_images_saved": 0,
                "platforms_searched": [],
                "aggregated_metrics": {
                    "total_engagement_score": 0,
                    "average_engagement": 0,
                    "total_estimated_views": 0,
                    "total_estimated_likes": 0,
                    "top_performing_platform": None
                },
                "viral_images": [],
                "fallback_used": False
            }
        
        # Calcular métricas
        platforms = list(set(r.get('platform', 'unknown') for r in results))
        total_engagement = sum(r.get('engagement_score', 0) for r in results)
        avg_engagement = total_engagement / len(results) if results else 0
        
        # Estimar views e likes baseado em engagement
        estimated_views = sum(r.get('engagement_score', 0) * 100 for r in results)
        estimated_likes = sum(r.get('engagement_score', 0) * 10 for r in results)
        
        # Top platform
        platform_counts = {}
        for r in results:
            platform = r.get('platform', 'unknown')
            platform_counts[platform] = platform_counts.get(platform, 0) + 1
        
        top_platform = max(platform_counts.items(), key=lambda x: x[1])[0] if platform_counts else None
        
        return {
            "search_completed_at": datetime.now().isoformat(),
            "total_images_found": len(results),
            "total_images_saved": len([r for r in results if r.get('local_path')]),
            "platforms_searched": platforms,
            "aggregated_metrics": {
                "total_engagement_score": total_engagement,
                "average_engagement": round(avg_engagement, 2),
                "total_estimated_views": estimated_views,
                "total_estimated_likes": estimated_likes,
                "top_performing_platform": top_platform
            },
            "viral_images": results,
            "fallback_used": False
        }