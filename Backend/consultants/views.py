from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, renderer_classes
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods


from django.http import FileResponse
import mimetypes
from functools import lru_cache
import hashlib
import threading
import sys
from django.core.mail import send_mail
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from .models import Consultant, Competence, AppelOffre, User, CriteresEvaluation, MatchingResult, Notification
from .models import DocumentGED, DocumentCategory, DocumentVersion, DocumentAccess, Document 
from .serializers import ConsultantSerializer, CompetenceSerializer, AppelOffreSerializer, CriteresEvaluationSerializer
from .serializers import DocumentGEDSerializer, DocumentCategorySerializer
from .email_service import send_registration_email, send_validation_email
from .competences_data import ALL_SKILLS,FINANCE_BANKING_SKILLS, ENERGY_TRANSITION_SKILLS, \
    INDUSTRY_MINING_SKILLS
import fitz  # PyMuPDF
from PIL import Image, ImageEnhance
import pytesseract
import spacy
import os
import re
from dotenv import load_dotenv
from django.utils.timezone import now
from decimal import Decimal
from datetime import datetime, timedelta
import logging
import subprocess
import shutil
from pathlib import Path
from django.core.management import call_command

# Configurer le logging
logger = logging.getLogger(__name__)

# Chargement des variables d'environnement
load_dotenv()

# Chargement du modèle NLP
try:
    nlp = spacy.load("en_core_web_sm")
except Exception as e:
    logger.error(f"Erreur lors du chargement du modèle spaCy: {e}")
    nlp = None


# ==========================================
# 🔥 NOUVEAUX ENDPOINTS POUR LE SCRAPING AVANCÉ
# ==========================================

@api_view(['DELETE'])
def clear_scraped_data(request):
    """
    Supprime tous les fichiers dans le dossier scraped_data
    """
    try:
        scraped_dir = Path.cwd() / 'scraped_data'
        
        if not scraped_dir.exists():
            return Response({
                'success': True,
                'message': 'Le dossier scraped_data n\'existe pas (rien à supprimer)',
                'deleted_count': 0
            })
        
        files = list(scraped_dir.glob('*'))
        file_count = len(files)
        
        for file_path in files:
            try:
                if file_path.is_file():
                    file_path.unlink()
                    logger.info(f"Fichier supprimé: {file_path.name}")
                elif file_path.is_dir():
                    shutil.rmtree(file_path)
                    logger.info(f"Dossier supprimé: {file_path.name}")
            except Exception as e:
                logger.warning(f"Erreur lors de la suppression de {file_path}: {e}")
        
        return Response({
            'success': True,
            'message': f'{file_count} fichier(s) supprimé(s) avec succès',
            'deleted_count': file_count
        })
        
    except Exception as e:
        logger.error(f"Erreur dans clear_scraped_data: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['POST'])
def run_scraping(request):
    """
    Exécute la commande de scraping avec les paramètres fournis
    """
    try:
        import sys
        
        data = request.data
        keywords = data.get('keywords', '')
        exclude_keywords = data.get('exclude_keywords', '')
        site = data.get('site', 'all')
        
        if keywords is None:
            keywords = ''
        if exclude_keywords is None:
            exclude_keywords = ''
        
        logger.info(f"Lancement du scraping - Site: {site}, Keywords: {keywords}, Exclude: {exclude_keywords}")
        
        python_path = sys.executable
        cmd = [python_path, 'manage.py', 'scraping', '--site', site]
        
        if keywords and keywords.strip():
            cmd.extend(['--keywords', keywords])
        
        if exclude_keywords and exclude_keywords.strip():
            cmd.extend(['--exclude-keywords', exclude_keywords])
        
        logger.info(f"Commande: {' '.join(cmd)}")
        logger.info(f"Python utilisé: {python_path}")
        
        # ✅ SOLUTION DÉFINITIVE : Ne pas utiliser text=True, décoder manuellement
        # ✅ Pour run_scraping
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=False,  # ← Désactiver le décodage automatique
            cwd=Path.cwd()
            )
        stdout_str = result.stdout.decode('utf-8', errors='replace') if result.stdout else ''
        stderr_str = result.stderr.decode('utf-8', errors='replace') if result.stderr else ''
        
        logger.info(f"STDOUT: {stdout_str[:500] if stdout_str else 'Vide'}")
        logger.info(f"STDERR: {stderr_str[:500] if stderr_str else 'Vide'}")
        logger.info(f"RETURN CODE: {result.returncode}")
        
        offers_count = 0
        if stdout_str:
            for line in stdout_str.split('\n'):
                if '✅ Offre' in line:
                    offers_count += 1
        
        if result.returncode == 0:
            logger.info(f"Scraping terminé avec succès: {offers_count} offres")
            return Response({
                'success': True,
                'message': f'Scraping terminé avec succès',
                'offers_count': offers_count,
                'output': stdout_str[-1000:] if stdout_str else '',
                'return_code': result.returncode
            })
        else:
            error_msg = stderr_str or 'Erreur lors du scraping'
            logger.error(f"Erreur lors du scraping: {error_msg}")
            return Response({
                'success': False,
                'error': error_msg,
                'offers_count': offers_count,
                'output': stdout_str[-1000:] if stdout_str else '',
                'return_code': result.returncode
            }, status=500)
        
    except Exception as e:
        logger.error(f"Erreur dans run_scraping: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['POST'])
def import_scraped_data_api(request):
    """
    Importe les données scrappées dans la base de données
    """
    try:
        logger.info("Début de l'importation des données scrappées")
        
        import sys
        import subprocess
        
        python_path = sys.executable
        cmd = [python_path, 'manage.py', 'import_scraped_data', '--drop']
        
        logger.info(f"Commande: {' '.join(cmd)}")
        
        result = subprocess.run(
            cmd,
            capture_output=False,
            text=False,  # ← Désactiver le décodage automatique
            timeout=6000,# 10 minutes max
            cwd=Path.cwd()
        )
        
        # Décoder manuellement
        stdout_str = result.stdout.decode('utf-8', errors='replace') if result.stdout else ''
        stderr_str = result.stderr.decode('utf-8', errors='replace') if result.stderr else ''
        
        logger.info(f"STDOUT: {stdout_str[:500] if stdout_str else 'Vide'}")
        logger.info(f"STDERR: {stderr_str[:500] if stderr_str else 'Vide'}")
        logger.info(f"RETURN CODE: {result.returncode}")
        
        # Compter les offres importées
        imported_count = 0
        if stdout_str:
            import re
            match = re.search(r'Total importées?\s*:\s*(\d+)', stdout_str, re.IGNORECASE)
            if match:
                imported_count = int(match.group(1))
            else:
                for line in stdout_str.split('\n'):
                    if 'importées' in line or 'importés' in line:
                        numbers = re.findall(r'\d+', line)
                        if numbers:
                            imported_count = int(numbers[-1])
        
        if result.returncode == 0:
            logger.info(f"Importation terminée avec succès: {imported_count} offres")
            return Response({
                'success': True,
                'message': 'Importation terminée avec succès',
                'imported_count': imported_count,
                'output': stdout_str[-1000:] if stdout_str else ''
            })
        else:
            error_msg = stderr_str or 'Erreur lors de l\'importation'
            logger.error(f"Erreur lors de l'importation: {error_msg}")
            return Response({
                'success': False,
                'error': error_msg,
                'output': stdout_str[-1000:] if stdout_str else ''
            }, status=500)
        
    except subprocess.TimeoutExpired:
        logger.error("Timeout: L'importation a pris plus de 2 minutes")
        return Response({
            'success': False,
            'error': "L'importation a pris trop de temps (>2 minutes)"
        }, status=408)
        
    except Exception as e:
        logger.error(f"Erreur dans import_scraped_data_api: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


# ==========================================
# ENDPOINTS EXISTANTS
# ==========================================

@api_view(['POST'])
def cleanup_orphaned_users(request):
    """Nettoie les utilisateurs qui n'ont plus de consultants associés"""
    try:
        consultant_user_ids = set(Consultant.objects.values_list('user_id', flat=True))
        orphaned_users = User.objects.filter(role='CONSULTANT').exclude(id__in=consultant_user_ids)
        count = orphaned_users.count()
        orphaned_users.delete()
        return Response({"message": f"{count} utilisateurs orphelins supprimés avec succès"})
    except Exception as e:
        return Response({"error": f"Erreur lors du nettoyage des utilisateurs: {str(e)}"}, status=500)


@ensure_csrf_cookie
@require_http_methods(["GET"])
@api_view(['GET'])
def get_csrf_token(request):
    """Endpoint pour récupérer le token CSRF"""
    try:
        csrf_token = get_token(request)
        logger.info("Token CSRF généré avec succès")
        return Response({
            'success': True,
            'csrf_token': csrf_token,
            'message': 'Token CSRF récupéré avec succès'
        })
    except Exception as e:
        logger.error(f"Erreur lors de la génération du token CSRF: {str(e)}")
        return Response({
            'success': False,
            'error': 'Erreur lors de la génération du token CSRF'
        }, status=500)


@api_view(['GET'])
def api_public_consultants(request):
    """Récupère la liste des consultants disponibles publiquement"""
    consultants = Consultant.objects.all()
    serializer = ConsultantSerializer(consultants, many=True)
    return Response(serializer.data)


@api_view(['GET', 'POST'])
@parser_classes([MultiPartParser, FormParser])
def admin_consultants(request):
    """Liste ou crée des consultants (accès admin)"""
    try:
        if request.method == 'GET':
            consultants = Consultant.objects.filter(is_validated=True)
            serializer = ConsultantSerializer(consultants, many=True)
            return Response({"success": True, "data": serializer.data})

        if request.method == 'POST':
            serializer = ConsultantSerializer(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des consultants: {str(e)}")
        return Response({"success": False, "error": str(e)}, status=500)


@api_view(['GET'])
def admin_consultants_corrected(request):
    """VERSION FINALE - Liste les consultants validés avec gestion des champs"""
    try:
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("SHOW COLUMNS FROM consultants_consultant")
            existing_fields = {row[0] for row in cursor.fetchall()}
        
        consultants = Consultant.objects.filter(is_validated=True)
        consultants_data = []
        for consultant in consultants:
            try:
                consultant_data = {
                    'id': consultant.id,
                    'nom': consultant.nom or '',
                    'prenom': consultant.prenom or '',
                    'email': consultant.email or '',
                    'telephone': consultant.telephone or '',
                    'pays': consultant.pays or '',
                    'ville': consultant.ville or '',
                    'domaine_principal': consultant.domaine_principal or 'DIGITAL',
                    'specialite': consultant.specialite or '',
                    'expertise': consultant.expertise or 'Débutant',
                    'statut': consultant.statut or 'En_attente',
                    'is_validated': consultant.is_validated,
                    'date_debut_dispo': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'date_fin_dispo': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'firstName': consultant.prenom or '',
                    'lastName': consultant.nom or '',
                    'phone': consultant.telephone or '',
                    'country': consultant.pays or '',
                    'city': consultant.ville or '',
                    'startAvailability': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'endAvailability': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'cv': consultant.cv.url if consultant.cv else None,
                    'photo': consultant.photo.url if consultant.photo else None,
                    'skills': '',
                    'created_at': consultant.created_at.isoformat() if consultant.created_at else None,
                    'updated_at': consultant.updated_at.isoformat() if consultant.updated_at else None,
                }
                try:
                    competences = Competence.objects.filter(consultant=consultant)
                    skills_list = [comp.nom_competence for comp in competences]
                    consultant_data['skills'] = ', '.join(skills_list)
                except Exception:
                    consultant_data['skills'] = ''
                consultants_data.append(consultant_data)
            except Exception as e:
                logger.error(f"Erreur traitement consultant {consultant.id}: {str(e)}")
                continue
        return Response({"success": True, "data": consultants_data})
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des consultants: {str(e)}")
        return Response({"success": False, "error": str(e)}, status=500)


@api_view(['GET', 'POST'])
def admin_consultants_fixed(request):
    """
    SOLUTION IMMÉDIATE - Liste ou crée des consultants sans utiliser les champs manquants
    """
    try:
        if request.method == 'GET':
            from django.db import connection
            
            with connection.cursor() as cursor:
                cursor.execute("SHOW COLUMNS FROM consultants_consultant")
                existing_fields = {row[0] for row in cursor.fetchall()}
            
            base_fields = [
                'id', 'nom', 'prenom', 'email', 'telephone', 'pays', 'ville',
                'date_debut_dispo', 'date_fin_dispo', 'domaine_principal', 
                'specialite', 'expertise', 'statut', 'is_validated', 
                'created_at', 'updated_at', 'cv', 'photo'
            ]
            
            valid_fields = [field for field in base_fields if field in existing_fields]
            consultants = Consultant.objects.filter(is_validated=True).only(*valid_fields)
            
            consultants_data = []
            for consultant in consultants:
                try:
                    consultant_data = {
                        'id': consultant.id,
                        'nom': getattr(consultant, 'nom', ''),
                        'prenom': getattr(consultant, 'prenom', ''),
                        'firstName': getattr(consultant, 'prenom', ''),
                        'lastName': getattr(consultant, 'nom', ''),
                        'email': getattr(consultant, 'email', ''),
                        'telephone': getattr(consultant, 'telephone', ''),
                        'phone': getattr(consultant, 'telephone', ''),
                        'pays': getattr(consultant, 'pays', ''),
                        'country': getattr(consultant, 'pays', ''),
                        'ville': getattr(consultant, 'ville', ''),
                        'city': getattr(consultant, 'ville', ''),
                        'date_debut_dispo': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                        'date_fin_dispo': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                        'startAvailability': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                        'endAvailability': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                        'domaine_principal': getattr(consultant, 'domaine_principal', 'DIGITAL'),
                        'specialite': getattr(consultant, 'specialite', ''),
                        'expertise': getattr(consultant, 'expertise', 'Débutant'),
                        'statut': getattr(consultant, 'statut', 'En_attente'),
                        'is_validated': getattr(consultant, 'is_validated', False),
                        'skills': '',
                        'cv': consultant.cv.url if consultant.cv else None,
                        'photo': consultant.photo.url if consultant.photo else None,
                        'created_at': consultant.created_at.isoformat() if consultant.created_at else None,
                        'updated_at': consultant.updated_at.isoformat() if consultant.updated_at else None,
                    }
                    
                    try:
                        competences = Competence.objects.filter(consultant=consultant)
                        skills_list = [comp.nom_competence for comp in competences]
                        consultant_data['skills'] = ', '.join(skills_list)
                    except Exception:
                        consultant_data['skills'] = ''
                    
                    consultants_data.append(consultant_data)
                    
                except Exception as e:
                    logger.error(f"Erreur traitement consultant {consultant.id}: {str(e)}")
                    continue
            
            return Response({"success": True, "data": consultants_data})

        elif request.method == 'POST':
            serializer = ConsultantSerializer(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des consultants: {str(e)}")
        return Response({"success": False, "error": str(e)}, status=500)


@api_view(['GET'])
def get_pending_consultants_safe(request):
    """VERSION FINALE ET SÉCURISÉE pour récupérer les consultants en attente"""
    try:
        logger.info("=== DÉBUT RÉCUPÉRATION CONSULTANTS EN ATTENTE ===")
        consultants_pending = Consultant.objects.filter(is_validated=False).select_related('user')
        logger.info(f"Nombre de consultants en attente trouvés: {consultants_pending.count()}")
        consultants_data = []
        for consultant in consultants_pending:
            try:
                consultant_data = {
                    'id': consultant.id,
                    'nom': getattr(consultant, 'nom', ''),
                    'prenom': getattr(consultant, 'prenom', ''),
                    'firstName': getattr(consultant, 'prenom', ''),
                    'lastName': getattr(consultant, 'nom', ''),
                    'email': getattr(consultant, 'email', ''),
                    'telephone': getattr(consultant, 'telephone', ''),
                    'phone': getattr(consultant, 'telephone', ''),
                    'pays': getattr(consultant, 'pays', ''),
                    'country': getattr(consultant, 'pays', ''),
                    'ville': getattr(consultant, 'ville', ''),
                    'city': getattr(consultant, 'ville', ''),
                    'date_debut_dispo': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'date_fin_dispo': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'domaine_principal': getattr(consultant, 'domaine_principal', 'DIGITAL'),
                    'specialite': getattr(consultant, 'specialite', ''),
                    'expertise': getattr(consultant, 'expertise', 'Débutant'),
                    'statut': getattr(consultant, 'statut', 'En_attente'),
                    'is_validated': getattr(consultant, 'is_validated', False),
                    'cv': consultant.cv.url if consultant.cv else None,
                    'photo': consultant.photo.url if consultant.photo else None,
                    'skills': '',
                    'created_at': consultant.created_at.isoformat() if consultant.created_at else None,
                    'updated_at': consultant.updated_at.isoformat() if consultant.updated_at else None,
                }
                try:
                    competences = Competence.objects.filter(consultant=consultant)
                    skills_list = [comp.nom_competence for comp in competences]
                    consultant_data['skills'] = ', '.join(skills_list)
                except Exception:
                    consultant_data['skills'] = ''
                consultants_data.append(consultant_data)
            except Exception as e:
                logger.error(f"Erreur traitement consultant {consultant.id}: {str(e)}")
                continue
        return Response({
            "success": True,
            "data": consultants_data,
            "count": len(consultants_data)
        })
    except Exception as e:
        logger.error(f"❌ Erreur critique dans get_pending_consultants_safe: {str(e)}")
        return Response({
            "success": False,
            "error": str(e),
            "message": "Erreur lors de la récupération des consultants en attente",
            "data": []
        }, status=500)


@api_view(['GET'])
def admin_pending_consultants_fixed(request):
    """Version corrigée de la récupération des consultants en attente"""
    try:
        logger.info("Récupération des consultants en attente - version corrigée")
        consultants = Consultant.objects.filter(is_validated=False)
        logger.info(f"Nombre de consultants en attente trouvés: {consultants.count()}")
        
        consultants_data = []
        for consultant in consultants:
            try:
                consultant_data = {
                    'id': consultant.id,
                    'nom': getattr(consultant, 'nom', ''),
                    'prenom': getattr(consultant, 'prenom', ''),
                    'firstName': getattr(consultant, 'prenom', ''),
                    'lastName': getattr(consultant, 'nom', ''),
                    'email': getattr(consultant, 'email', ''),
                    'telephone': getattr(consultant, 'telephone', ''),
                    'phone': getattr(consultant, 'telephone', ''),
                    'pays': getattr(consultant, 'pays', ''),
                    'country': getattr(consultant, 'pays', ''),
                    'ville': getattr(consultant, 'ville', ''),
                    'city': getattr(consultant, 'ville', ''),
                    'date_debut_dispo': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'date_fin_dispo': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'startAvailability': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'endAvailability': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'domaine_principal': getattr(consultant, 'domaine_principal', 'DIGITAL'),
                    'specialite': getattr(consultant, 'specialite', ''),
                    'expertise': getattr(consultant, 'expertise', 'Débutant'),
                    'statut': getattr(consultant, 'statut', 'En_attente'),
                    'is_validated': getattr(consultant, 'is_validated', False),
                    'cv': consultant.cv.url if getattr(consultant, 'cv', None) else None,
                    'photo': consultant.photo.url if getattr(consultant, 'photo', None) else None,
                    'skills': '',
                    'created_at': consultant.created_at.isoformat() if consultant.created_at else None,
                    'updated_at': consultant.updated_at.isoformat() if consultant.updated_at else None,
                }
                try:
                    competences = Competence.objects.filter(consultant=consultant)
                    skills_list = [comp.nom_competence for comp in competences]
                    consultant_data['skills'] = ', '.join(skills_list)
                except Exception:
                    consultant_data['skills'] = ''
                consultants_data.append(consultant_data)
            except Exception as e:
                logger.error(f"Erreur traitement consultant {consultant.id}: {str(e)}")
                continue
        
        return Response({
            "success": True,
            "data": consultants_data,
            "count": len(consultants_data)
        })
    except Exception as e:
        logger.error(f"Erreur critique dans admin_pending_consultants_fixed: {str(e)}")
        return Response({
            "success": False,
            "error": str(e),
            "message": "Erreur lors de la récupération des consultants en attente"
        }, status=500)


@api_view(['GET'])
def get_consultants_pending(request):
    """
    Récupère la liste des consultants en attente de validation
    VERSION SÉCURISÉE avec gestion des champs manquants
    """
    try:
        consultants_pending = Consultant.objects.filter(is_validated=False).select_related('user')
        consultants_data = []
        for consultant in consultants_pending:
            try:
                consultant_data = {
                    'id': consultant.id,
                    'nom': getattr(consultant, 'nom', ''),
                    'prenom': getattr(consultant, 'prenom', ''),
                    'firstName': getattr(consultant, 'firstName') or getattr(consultant, 'prenom', ''),
                    'lastName': getattr(consultant, 'lastName') or getattr(consultant, 'nom', ''),
                    'email': getattr(consultant, 'email', ''),
                    'telephone': getattr(consultant, 'telephone', ''),
                    'phone': getattr(consultant, 'phone') or getattr(consultant, 'telephone', ''),
                    'pays': getattr(consultant, 'pays', ''),
                    'country': getattr(consultant, 'country') or getattr(consultant, 'pays', ''),
                    'ville': getattr(consultant, 'ville', ''),
                    'city': getattr(consultant, 'city') or getattr(consultant, 'ville', ''),
                    'date_debut_dispo': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'date_fin_dispo': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'startAvailability': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'endAvailability': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'domaine_principal': getattr(consultant, 'domaine_principal', 'DIGITAL'),
                    'specialite': getattr(consultant, 'specialite', ''),
                    'expertise': getattr(consultant, 'expertise', 'Débutant'),
                    'statut': getattr(consultant, 'statut', 'En_attente'),
                    'is_validated': getattr(consultant, 'is_validated', False),
                    'cv': consultant.cv.url if getattr(consultant, 'cv') else None,
                    'photo': consultant.photo.url if getattr(consultant, 'photo') else None,
                    'skills': '',
                    'created_at': consultant.created_at.isoformat() if consultant.created_at else None,
                    'updated_at': consultant.updated_at.isoformat() if consultant.updated_at else None,
                }
                try:
                    competences = Competence.objects.filter(consultant=consultant)
                    skills_list = [comp.nom_competence for comp in competences]
                    consultant_data['skills'] = ', '.join(skills_list)
                except Exception:
                    consultant_data['skills'] = ''
                consultants_data.append(consultant_data)
            except Exception as e:
                logger.error(f"Erreur traitement consultant {consultant.id}: {str(e)}")
                continue
        
        return Response({
            "success": True,
            "data": consultants_data,
            "count": len(consultants_data)
        })
        
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des consultants en attente: {str(e)}")
        return Response({
            "success": False,
            "error": f"Erreur lors de la récupération des consultants en attente: {str(e)}"
        }, status=500)


@api_view(['GET'])
def get_all_consultants(request):
    """
    Récupère la liste de tous les consultants
    VERSION SÉCURISÉE avec gestion des champs manquants
    """
    try:
        statut_filter = request.GET.get('statut', None)
        validated_filter = request.GET.get('validated', None)
        search = request.GET.get('search', '')
        
        consultants_query = Consultant.objects.all().select_related('user')
        
        if statut_filter:
            consultants_query = consultants_query.filter(statut=statut_filter)
        if validated_filter is not None:
            validated_bool = validated_filter.lower() == 'true'
            consultants_query = consultants_query.filter(is_validated=validated_bool)
        if search:
            consultants_query = consultants_query.filter(
                Q(nom__icontains=search) |
                Q(prenom__icontains=search) |
                Q(email__icontains=search)
            )
        
        consultants_data = []
        for consultant in consultants_query:
            try:
                consultant_data = {
                    'id': consultant.id,
                    'nom': getattr(consultant, 'nom', ''),
                    'prenom': getattr(consultant, 'prenom', ''),
                    'firstName': getattr(consultant, 'firstName') or getattr(consultant, 'prenom', ''),
                    'lastName': getattr(consultant, 'lastName') or getattr(consultant, 'nom', ''),
                    'email': getattr(consultant, 'email', ''),
                    'telephone': getattr(consultant, 'telephone', ''),
                    'phone': getattr(consultant, 'phone') or getattr(consultant, 'telephone', ''),
                    'pays': getattr(consultant, 'pays', ''),
                    'country': getattr(consultant, 'country') or getattr(consultant, 'pays', ''),
                    'ville': getattr(consultant, 'ville', ''),
                    'city': getattr(consultant, 'city') or getattr(consultant, 'ville', ''),
                    'date_debut_dispo': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'date_fin_dispo': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'startAvailability': consultant.date_debut_dispo.isoformat() if consultant.date_debut_dispo else None,
                    'endAvailability': consultant.date_fin_dispo.isoformat() if consultant.date_fin_dispo else None,
                    'domaine_principal': getattr(consultant, 'domaine_principal', 'DIGITAL'),
                    'specialite': getattr(consultant, 'specialite', ''),
                    'expertise': getattr(consultant, 'expertise', 'Débutant'),
                    'statut': getattr(consultant, 'statut', 'En_attente'),
                    'is_validated': getattr(consultant, 'is_validated', False),
                    'cv': consultant.cv.url if getattr(consultant, 'cv') else None,
                    'photo': consultant.photo.url if getattr(consultant, 'photo') else None,
                    'skills': '',
                    'created_at': consultant.created_at.isoformat() if consultant.created_at else None,
                    'updated_at': consultant.updated_at.isoformat() if consultant.updated_at else None,
                }
                try:
                    competences = Competence.objects.filter(consultant=consultant)
                    skills_list = [comp.nom_competence for comp in competences]
                    consultant_data['skills'] = ', '.join(skills_list)
                except Exception:
                    consultant_data['skills'] = ''
                consultants_data.append(consultant_data)
            except Exception as e:
                logger.error(f"Erreur traitement consultant {consultant.id}: {str(e)}")
                continue
        
        return Response({
            "success": True,
            "data": consultants_data,
            "count": len(consultants_data)
        })
        
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des consultants: {str(e)}")
        return Response({
            "success": False,
            "error": f"Erreur lors de la récupération des consultants: {str(e)}"
        }, status=500)


@api_view(['POST'])
def admin_login(request):
    """
    Connecte un administrateur existant
    """
    username = request.data.get('username')
    password = request.data.get('password')

    logger.info(f"Tentative de connexion admin: {username}")

    try:
        user = User.objects.get(username=username)

        if not user.check_password(password):
            return Response({"error": "Mot de passe incorrect"}, status=400)

        if user.role != 'ADMIN':
            return Response({"error": "Ce compte n'est pas un administrateur"}, status=403)

        return Response({
            "admin_id": user.id,
            "username": user.username,
            "role": user.role
        })
    except User.DoesNotExist:
        return Response({"error": "Utilisateur non trouvé"}, status=404)
    except Exception as e:
        logger.error(f"Erreur lors de la connexion admin: {e}")
        return Response({"error": "Une erreur s'est produite lors de la connexion"}, status=500)


@api_view(['GET'])
def consultant_matches(request, consultant_id):
    """Endpoint pour récupérer les meilleurs matchings pour un consultant"""
    limit = int(request.query_params.get('limit', 5))
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        matchings = MatchingResult.objects.filter(
            consultant_id=consultant_id
        ).select_related('appel_offre').order_by('-score')[:limit]

        results = []
        for matching in matchings:
            appel_offre = matching.appel_offre
            results.append({
                'id': matching.id,
                'appel_offre_id': appel_offre.id,
                'appel_offre_name': getattr(appel_offre, 'titre', getattr(appel_offre, 'nom_projet', 'Titre non défini')),
                'client': getattr(appel_offre, 'client', 'Client non spécifié'),
                'date_debut': getattr(appel_offre, 'date_debut', getattr(appel_offre, 'date_de_publication', None)),
                'date_fin': getattr(appel_offre, 'date_fin', getattr(appel_offre, 'date_limite', None)),
                'score': float(matching.score),
                'is_validated': matching.is_validated
            })

        return Response({
            'success': True,
            'matches': results
        })
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des matchings pour le consultant {consultant_id}: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['GET', 'POST'])
def matching_for_offer_updated(request, appel_offre_id):
    """Endpoint pour générer ou récupérer des matchings pour un appel d'offre scrapé"""
    logger.info(f"Requête {request.method} reçue pour appel d'offre scrapé ID {appel_offre_id}")
    
    try:
        appel_offre_id = int(appel_offre_id)
    except ValueError:
        return Response({
            'success': False,
            'error': f"ID d'appel d'offre invalide: {appel_offre_id}"
        }, status=400)

    try:
        appel_offre = AppelOffre.objects.get(id=appel_offre_id)
        logger.info(f"Appel d'offre trouvé: {appel_offre.titre}")
    except AppelOffre.DoesNotExist:
        logger.error(f"Appel d'offre avec ID {appel_offre_id} introuvable")
        return Response({
            'success': False,
            'error': f"Appel d'offre avec ID {appel_offre_id} introuvable"
        }, status=404)
    except Exception as e:
        logger.error(f"Erreur lors de la récupération de l'AO {appel_offre_id}: {str(e)}")
        return Response({
            'success': False,
            'error': f"Erreur lors de la récupération de l'appel d'offre: {str(e)}"
        }, status=500)

    if request.method == 'GET':
        try:
            matches = MatchingResult.objects.filter(
                appel_offre_id=appel_offre_id
            ).order_by('-score')

            logger.info(f"{matches.count()} matchings trouvés pour l'AO scrapé {appel_offre_id}")

            if not matches.exists():
                return Response({
                    'success': True,
                    'matches': []
                })

            result = []
            for match in matches:
                consultant = match.consultant
                try:
                    try:
                        date_score = calculate_date_match_score_updated(consultant, match.appel_offre)
                        skills_score = calculate_skills_match_score_updated(consultant, match.appel_offre)
                        calculated_score = (date_score * 0.3) + (skills_score * 0.7)
                        stored_score = float(match.score)
                        
                        if abs(calculated_score - stored_score) > 5:
                            match.score = Decimal(str(calculated_score))
                            match.save(update_fields=['score'])
                            stored_score = calculated_score
                    except Exception as score_error:
                        logger.warning(f"Erreur lors du recalcul des scores: {str(score_error)}")
                        date_score = 0
                        skills_score = 0
                        stored_score = float(match.score)

                    stored_score = max(0, min(100, float(stored_score)))

                    try:
                        top_skills = get_top_skills_updated(consultant)
                    except Exception:
                        top_skills = []

                    result.append({
                        'id': match.id,
                        'consultant_id': consultant.id,
                        'consultant_name': f"{consultant.prenom or ''} {consultant.nom or ''}".strip(),
                        'consultant_expertise': consultant.expertise or "Débutant",
                        'email': consultant.email or '',
                        'domaine_principal': consultant.domaine_principal or 'DIGITAL',
                        'specialite': consultant.specialite or "",
                        'top_skills': top_skills,
                        'date_match_score': round(date_score, 1),
                        'skills_match_score': round(skills_score, 1),
                        'score': stored_score,
                        'is_validated': match.is_validated
                    })
                except Exception as match_error:
                    logger.error(f"Erreur traitement match {match.id}: {str(match_error)}")
                    continue

            sorted_result = sorted(result, key=lambda x: x['score'], reverse=True)
            return Response({
                'success': True,
                'matches': sorted_result
            })
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des matchings: {str(e)}")
            return Response({
                'success': False,
                'error': f"Erreur lors de la récupération des matchings: {str(e)}"
            }, status=500)

    elif request.method == 'POST':
        try:
            logger.info(f"Génération de nouveaux matchings pour l'AO scrapé {appel_offre_id}")
            
            consultants = Consultant.objects.filter(
                is_validated=True,
                statut='Actif'
            ).exclude(
                date_debut_dispo=None
            ).exclude(
                date_fin_dispo=None
            )
            
            if not consultants.exists():
                logger.warning(f"Aucun consultant disponible pour le matching")
                return Response({
                    'success': False,
                    'error': "Aucun consultant disponible pour le matching"
                }, status=404)
            
            deleted_count, _ = MatchingResult.objects.filter(appel_offre=appel_offre).delete()
            logger.info(f"{deleted_count} anciens matchings supprimés pour l'AO {appel_offre_id}")
            
            try:
                clear_score_cache()
            except Exception as cache_error:
                logger.warning(f"Erreur nettoyage cache: {str(cache_error)}")
            
            results = []
            score_stats = {"min": 100, "max": 0, "total": 0, "count": 0}
            
            for consultant in consultants:
                try:
                    try:
                        date_score = calculate_date_match_score_updated(consultant, appel_offre)
                    except Exception:
                        date_score = 0
                    
                    try:
                        skills_score = calculate_skills_match_score_updated(consultant, appel_offre)
                    except Exception:
                        skills_score = 0
                    
                    final_score = (date_score * 0.3) + (skills_score * 0.7)
                    final_score = min(100, max(0, final_score))
                    
                    if score_stats["count"] == 0:
                        score_stats["min"] = final_score
                        score_stats["max"] = final_score
                    else:
                        score_stats["min"] = min(score_stats["min"], final_score)
                        score_stats["max"] = max(score_stats["max"], final_score)
                    
                    score_stats["total"] += final_score
                    score_stats["count"] += 1
                    
                    try:
                        matching = MatchingResult.objects.create(
                            consultant=consultant,
                            appel_offre=appel_offre,
                            score=Decimal(str(final_score)),
                            is_validated=False
                        )
                        
                        try:
                            top_skills = get_top_skills_updated(consultant)
                        except Exception:
                            top_skills = []
                        
                        results.append({
                            'id': matching.id,
                            'consultant_id': consultant.id,
                            'consultant_name': f"{consultant.prenom or ''} {consultant.nom or ''}".strip(),
                            'consultant_expertise': consultant.expertise or "Débutant",
                            'email': consultant.email or '',
                            'domaine_principal': consultant.domaine_principal or 'DIGITAL',
                            'specialite': consultant.specialite or "",
                            'top_skills': top_skills,
                            'date_match_score': float(date_score),
                            'skills_match_score': float(skills_score),
                            'score': float(final_score),
                            'is_validated': False
                        })
                    except Exception as save_error:
                        logger.error(f"Erreur sauvegarde matching pour consultant {consultant.id}: {str(save_error)}")
                        continue
                except Exception as e:
                    logger.error(f"Erreur lors du calcul pour le consultant {consultant.id}: {str(e)}")
                    continue
            
            if results:
                score_stats["avg"] = score_stats["total"] / score_stats["count"]
                logger.info(f"Matchings générés: {len(results)}, score moyen: {score_stats['avg']:.2f}%")
            else:
                score_stats["avg"] = 0
                logger.warning("Aucun matching généré")
            
            sorted_results = sorted(results, key=lambda x: x['score'], reverse=True)
            
            return Response({
                'success': True,
                'matches': sorted_results,
                'stats': score_stats,
                'appel_offre_info': {
                    'id': appel_offre.id,
                    'titre': appel_offre.titre,
                    'client': appel_offre.client,
                    'has_description': bool(appel_offre.description),
                    'has_criteria': CriteresEvaluation.objects.filter(appel_offre=appel_offre).exists()
                }
            })
        except Exception as e:
            logger.error(f"Exception lors de la génération des matchings: {str(e)}")
            return Response({
                'success': False,
                'error': f"Erreur lors de la génération des matchings: {str(e)}"
            }, status=500)
    else:
        return Response({
            'success': False,
            'error': f"Méthode {request.method} non supportée"
        }, status=405)


def clear_score_cache():
    """Nettoie le cache des scores de matching"""
    global _score_cache
    try:
        _score_cache.clear()
        logger.info("Cache des scores nettoyé")
    except Exception as e:
        logger.warning(f"Erreur lors du nettoyage du cache: {str(e)}")


def get_top_skills_updated(consultant, limit=5):
    """Récupère les compétences principales d'un consultant de manière sécurisée"""
    try:
        top_skills = Competence.objects.filter(consultant=consultant).order_by('-niveau')[:limit]
        return [skill.nom_competence for skill in top_skills if skill.nom_competence]
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des compétences: {str(e)}")
        return []


@api_view(['PUT', 'DELETE'])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def admin_consultant_detail(request, pk):
    """Gère un consultant spécifique - ENDPOINT PRINCIPAL CORRIGÉ"""
    if request.method == 'DELETE':
        return handle_consultant_deletion(request, pk)
    elif request.method == 'PUT':
        try:
            consultant = get_object_or_404(Consultant, pk=pk)
            serializer = ConsultantSerializer(consultant, data=request.data, partial=True)
            if serializer.is_valid():
                updated_consultant = serializer.save()
                if 'email' in request.data and consultant.user:
                    try:
                        consultant.user.email = request.data['email']
                        consultant.user.username = request.data['email']
                        consultant.user.save()
                        logger.info(f"Utilisateur mis à jour pour consultant {pk}")
                    except Exception as user_error:
                        logger.error(f"Erreur mise à jour utilisateur: {user_error}")
                
                response_serializer = ConsultantSerializer(updated_consultant)
                logger.info(f"Consultant {pk} modifié avec succès")
                return Response({
                    'success': True,
                    'data': response_serializer.data,
                    'message': f'Consultant {updated_consultant.prenom} {updated_consultant.nom} modifié avec succès'
                }, status=200)
            else:
                logger.error(f"Erreurs de validation: {serializer.errors}")
                return Response({
                    'success': False,
                    'errors': serializer.errors,
                    'message': 'Erreurs de validation'
                }, status=400)
        except Exception as e:
            logger.error(f"Erreur mise à jour consultant {pk}: {str(e)}")
            return Response({
                'success': False,
                'error': str(e)
            }, status=500)
    else:  # GET
        try:
            consultant = get_object_or_404(Consultant, pk=pk)
            serializer = ConsultantSerializer(consultant)
            return Response({
                'success': True,
                'data': serializer.data
            })
        except Exception as e:
            logger.error(f"Erreur récupération consultant {pk}: {str(e)}")
            return Response({
                'success': False,
                'error': str(e)
            }, status=500)


@api_view(['DELETE'])
def admin_consultant_detail_delete(request, pk):
    """
    Supprime un consultant (rejet) - ENDPOINT SPÉCIFIQUE POUR LA SUPPRESSION
    """
    return handle_consultant_deletion(request, pk)


def handle_consultant_deletion(request, pk):
    """Logique de suppression des consultants - FONCTION INTERNE"""
    try:
        consultant = get_object_or_404(Consultant, pk=pk)
        logger.info(f"=== DÉBUT SUPPRESSION CONSULTANT {pk} ===")
        
        user = consultant.user
        consultant_name = f"{consultant.prenom} {consultant.nom}"
        consultant_id = consultant.id
        consultant_email = consultant.email
        
        with transaction.atomic():
            try:
                notifications_deleted = 0
                try:
                    from .models import Notification
                    notifications = Notification.objects.filter(consultant=consultant)
                    notifications_deleted = notifications.count()
                    notifications.delete()
                    logger.info(f"✅ {notifications_deleted} notifications supprimées")
                except ImportError:
                    logger.info("ℹ️ Modèle Notification non disponible")
            except Exception as e:
                logger.warning(f"⚠️ Erreur suppression notifications: {e}")
                notifications_deleted = 0

            try:
                matchings_deleted = 0
                try:
                    from .models import MatchingResult
                    matchings = MatchingResult.objects.filter(consultant=consultant)
                    matchings_deleted = matchings.count()
                    matchings.delete()
                    logger.info(f"✅ {matchings_deleted} matchings supprimés")
                except ImportError:
                    logger.info("ℹ️ Modèle MatchingResult non disponible")
            except Exception as e:
                logger.warning(f"⚠️ Erreur suppression matchings: {e}")
                matchings_deleted = 0

            try:
                competences = Competence.objects.filter(consultant=consultant)
                competences_deleted = competences.count()
                competences.delete()
                logger.info(f"✅ {competences_deleted} compétences supprimées")
            except Exception as e:
                logger.warning(f"⚠️ Erreur suppression compétences: {e}")
                competences_deleted = 0

            try:
                doc_ged_updated = 0
                try:
                    from .models import DocumentGED
                    documents = DocumentGED.objects.filter(consultant=consultant)
                    doc_ged_updated = documents.update(consultant=None)
                    logger.info(f"✅ {doc_ged_updated} documents GED déliés")
                except ImportError:
                    logger.info("ℹ️ Modèle DocumentGED non disponible")
            except Exception as e:
                logger.warning(f"⚠️ Erreur mise à jour documents GED: {e}")
                doc_ged_updated = 0

            try:
                missions_deleted = 0
                try:
                    from .models import Mission
                    missions = Mission.objects.filter(consultant=consultant)
                    missions_deleted = missions.count()
                    missions.delete()
                    logger.info(f"✅ {missions_deleted} missions supprimées")
                except ImportError:
                    logger.info("ℹ️ Modèle Mission non disponible")
            except Exception as e:
                logger.warning(f"⚠️ Erreur suppression missions: {e}")
                missions_deleted = 0

            files_deleted = []
            if consultant.cv and consultant.cv.name:
                try:
                    cv_path = consultant.cv.path
                    if os.path.exists(cv_path):
                        os.remove(cv_path)
                        files_deleted.append(f"CV: {cv_path}")
                        logger.info(f"✅ Fichier CV supprimé: {cv_path}")
                except Exception as e:
                    logger.warning(f"⚠️ Erreur suppression CV: {e}")
            
            if consultant.photo and consultant.photo.name:
                try:
                    photo_path = consultant.photo.path
                    if os.path.exists(photo_path):
                        os.remove(photo_path)
                        files_deleted.append(f"Photo: {photo_path}")
                        logger.info(f"✅ Fichier photo supprimé: {photo_path}")
                except Exception as e:
                    logger.warning(f"⚠️ Erreur suppression photo: {e}")

            try:
                cv_standardises_deleted = 0
                cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
                if os.path.exists(cv_dir):
                    patterns = [
                        f"standardized_cv_{consultant_id}_",
                        f"CV_Richat_{consultant.prenom}_{consultant.nom}",
                        f"CV_Richat_{consultant.nom}_{consultant.prenom}"
                    ]
                    for filename in os.listdir(cv_dir):
                        if filename.endswith('.pdf'):
                            if any(pattern in filename for pattern in patterns if pattern):
                                try:
                                    file_path = os.path.join(cv_dir, filename)
                                    os.remove(file_path)
                                    cv_standardises_deleted += 1
                                    files_deleted.append(f"CV standardisé: {filename}")
                                    logger.info(f"✅ CV standardisé supprimé: {filename}")
                                except Exception as e:
                                    logger.warning(f"⚠️ Erreur suppression CV standardisé {filename}: {e}")
                logger.info(f"✅ {cv_standardises_deleted} CV standardisés supprimés")
            except Exception as e:
                logger.warning(f"⚠️ Erreur suppression CV standardisés: {e}")
                cv_standardises_deleted = 0

            try:
                consultant.delete()
                logger.info(f"✅ Consultant {consultant_id} supprimé de la base de données")
            except Exception as e:
                logger.error(f"❌ Erreur critique suppression consultant: {e}")
                raise e

            user_deleted = False
            if user:
                try:
                    user_id = user.id
                    user_username = user.username
                    has_other_relations = False
                    other_consultants = Consultant.objects.filter(user=user).exists()
                    if other_consultants:
                        has_other_relations = True
                        logger.info(f"ℹ️ Utilisateur {user_id} a d'autres consultants, conservation")
                    if not has_other_relations:
                        user.delete()
                        user_deleted = True
                        logger.info(f"✅ Utilisateur {user_id} ({user_username}) supprimé")
                    else:
                        logger.info(f"ℹ️ Utilisateur {user_id} conservé (autres relations)")
                except Exception as e:
                    logger.error(f"❌ Erreur suppression utilisateur: {e}")
                    user_deleted = False

        deletion_summary = {
            'consultant_id': consultant_id,
            'consultant_name': consultant_name,
            'consultant_email': consultant_email,
            'notifications_deleted': notifications_deleted,
            'matchings_deleted': matchings_deleted,
            'competences_deleted': competences_deleted,
            'missions_deleted': missions_deleted,
            'documents_ged_unlinked': doc_ged_updated,
            'files_deleted': files_deleted,
            'cv_standardises_deleted': cv_standardises_deleted,
            'user_deleted': user_deleted,
            'total_files_deleted': len(files_deleted)
        }

        logger.info(f"✅ SUPPRESSION TERMINÉE AVEC SUCCÈS")
        return Response({
            'success': True,
            'message': f'Consultant "{consultant_name}" supprimé avec succès',
            'deletion_summary': deletion_summary
        }, status=200)

    except Exception as e:
        logger.error(f"❌ ERREUR CRITIQUE lors de la suppression du consultant {pk}: {str(e)}")
        return Response({
            'success': False,
            'error': f'Erreur lors de la suppression: {str(e)}',
            'consultant_id': pk
        }, status=500)


@api_view(['PUT'])
def admin_validate_consultant(request, pk):
    """Valide un consultant"""
    try:
        consultant = get_object_or_404(Consultant, pk=pk)
        logger.info(f"=== VALIDATION CONSULTANT {pk} ===")
        consultant.is_validated = True
        consultant.statut = 'Actif'
        consultant.save(update_fields=['is_validated', 'statut'])
        try:
            from .email_service import send_validation_email
            send_validation_email(consultant)
            logger.info(f"Email de validation envoyé à {consultant.email}")
        except Exception as e:
            logger.error(f"Erreur lors de l'envoi de l'email de validation: {str(e)}")
        return Response({
            "success": True,
            "message": f"Consultant {consultant.prenom} {consultant.nom} validé avec succès"
        })
    except Exception as e:
        logger.error(f"❌ Erreur lors de la validation du consultant {pk}: {str(e)}")
        return Response({
            "success": False,
            "error": str(e)
        }, status=500)


@api_view(['GET'])
def consultant_competences(request, consultant_id):
    """Récupère les compétences d'un consultant spécifique"""
    consultant = get_object_or_404(Consultant, id=consultant_id)
    competences = Competence.objects.filter(consultant=consultant)
    serializer = CompetenceSerializer(competences, many=True)
    return Response(serializer.data)


@api_view(['POST'])
def add_consultant_competence(request, consultant_id):
    """Ajoute une compétence à un consultant"""
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        nom_competence = request.data.get('nom_competence')
        niveau = request.data.get('niveau', 1)

        if not nom_competence:
            return Response({"error": "Nom de compétence requis"}, status=400)

        if Competence.objects.filter(consultant=consultant, nom_competence__iexact=nom_competence).exists():
            return Response({"error": "Cette compétence existe déjà pour ce consultant"}, status=400)

        competence = Competence.objects.create(
            consultant=consultant,
            nom_competence=nom_competence,
            niveau=niveau
        )

        nb = Competence.objects.filter(consultant=consultant).count()
        consultant.expertise = "Expert" if nb >= 10 else "Intermédiaire" if nb >= 5 else "Débutant"
        consultant.save()

        return Response(CompetenceSerializer(competence).data, status=201)
    except Exception as e:
        return Response({"error": str(e)}, status=500)


@api_view(['DELETE'])
def delete_consultant_competence(request, consultant_id, competence_id):
    """Supprime une compétence d'un consultant"""
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        competence = get_object_or_404(Competence, id=competence_id, consultant=consultant)
        competence.delete()
        nb = Competence.objects.filter(consultant=consultant).count()
        consultant.expertise = "Expert" if nb >= 10 else "Intermédiaire" if nb >= 5 else "Débutant"
        consultant.save()
        return Response(status=204)
    except Exception as e:
        return Response({"error": str(e)}, status=500)


@api_view(['GET'])
def get_competences_by_domain(request, domain):
    """Récupère toutes les compétences d'un domaine spécifique"""
    if domain not in ALL_SKILLS:
        return Response({"error": "Domaine invalide"}, status=400)
    competences = ALL_SKILLS[domain]
    return Response({"domain": domain, "competences": competences})


@api_view(['GET'])
def get_all_domains(request):
    """Récupère la liste des domaines avec un échantillon de compétences"""
    domains = []
    for domain, skills in ALL_SKILLS.items():
        sample_skills = skills[:5]
        domains.append({
            "code": domain,
            "name": dict(Consultant.SPECIALITES_CHOICES)[domain],
            "sample_skills": sample_skills
        })
    return Response({"domains": domains})


@api_view(['GET'])
def dashboard_stats(request):
    """Récupère les statistiques pour le tableau de bord admin"""
    try:
        from django.utils import timezone
        from django.db.models import Count
        
        consultants_count = Consultant.objects.count()
        appels_total = AppelOffre.objects.count()
        
        now = timezone.now().date()
        offres_actives = AppelOffre.objects.filter(date_limite__gte=now).count()
        offres_expirees = AppelOffre.objects.filter(date_limite__lt=now).count()
        offres_sans_date = AppelOffre.objects.filter(date_limite__isnull=True).count()
        offres_actives += offres_sans_date

        try:
            validated_matches = MatchingResult.objects.filter(is_validated=True).count()
        except Exception as e:
            logger.warning(f"Erreur lors du calcul des matchings validés: {e}")
            validated_matches = 0
        
        try:
            total_matches = MatchingResult.objects.count()
            if total_matches > 0:
                matching_success_rate = round((validated_matches / total_matches) * 100)
            else:
                matching_success_rate = 75
        except Exception as e:
            logger.warning(f"Erreur lors du calcul du taux de succès: {e}")
            matching_success_rate = 75
        
        try:
            from django.db.models import Avg
            avg_score_result = MatchingResult.objects.aggregate(avg_score=Avg('score'))
            avg_matching_score = round(avg_score_result['avg_score'] or 0)
        except Exception as e:
            logger.warning(f"Erreur lors du calcul du score moyen: {e}")
            avg_matching_score = 0
        
        try:
            pending_validations = Consultant.objects.filter(is_validated=False).count()
        except Exception as e:
            logger.warning(f"Erreur lors du calcul des consultants en attente: {e}")
            pending_validations = 0
        
        try:
            estimated_revenue = validated_matches * 150000
        except:
            estimated_revenue = 0
        
        try:
            from .models import DocumentGED
            documents_count = DocumentGED.objects.count()
        except ImportError:
            documents_count = 0
        except Exception as e:
            logger.warning(f"Erreur lors du comptage des documents: {e}")
            documents_count = 0

        try:
            derniers_consultants = Consultant.objects.order_by('-created_at')[:3]
        except:
            derniers_consultants = []
        
        try:
            derniers_appels = AppelOffre.objects.order_by('-date_de_publication', '-created_at')[:3]
        except:
            derniers_appels = []

        try:
            projects_by_domain = {}
            domain_stats = Consultant.objects.values('domaine_principal').annotate(count=Count('id'))
            for stat in domain_stats:
                domain_code = stat['domaine_principal']
                if domain_code:
                    domain_name = dict(Consultant.SPECIALITES_CHOICES).get(domain_code, domain_code)
                    projects_by_domain[domain_name] = stat['count']
            
            consultants_by_status = {}
            status_stats = Consultant.objects.values('statut').annotate(count=Count('id'))
            for stat in status_stats:
                statut = stat['statut'] or "Actif"
                consultants_by_status[statut] = stat['count']
            
            consultants_by_expertise = {}
            expertise_stats = Consultant.objects.values('expertise').annotate(count=Count('id'))
            for stat in expertise_stats:
                expertise = stat['expertise'] or "Débutant"
                consultants_by_expertise[expertise] = stat['count']
        except Exception as e:
            logger.warning(f"Erreur lors du calcul des statistiques détaillées: {e}")
            projects_by_domain = {}
            consultants_by_status = {"Actif": consultants_count}
            consultants_by_expertise = {"Débutant": consultants_count}

        data = {
            "consultants_count": consultants_count,
            "appels_total": appels_total,
            "offres_actives": offres_actives,
            "offres_expirees": offres_expirees,
            "validated_matches": validated_matches,
            "matching_success_rate": matching_success_rate,
            "avg_matching_score": avg_matching_score,
            "projects_by_domain": projects_by_domain,
            "consultants_by_status": consultants_by_status,
            "consultants_by_expertise": consultants_by_expertise,
            "documents_count": documents_count,
            "pending_validations": pending_validations,
            "total_revenue": estimated_revenue,
            "active_projects": offres_actives,
            "derniers_consultants": [
                {
                    "nom": f"{c.prenom or ''} {c.nom or ''}".strip(),
                    "specialite": c.specialite or c.domaine_principal or "Non spécifié",
                    "date": c.created_at.strftime('%d/%m/%Y') if c.created_at else "Non défini"
                } for c in derniers_consultants
            ],
            "derniers_appels": [
                {
                    "title": a.titre or "Titre non défini",
                    "client": a.client or "Client non spécifié", 
                    "date": a.date_de_publication.strftime('%d/%m/%Y') if a.date_de_publication else a.created_at.strftime('%d/%m/%Y') if a.created_at else "Non défini"
                } for a in derniers_appels
            ]
        }
        
        logger.info(f"Statistiques calculées - Consultants: {consultants_count}, Appels: {appels_total}")
        return Response(data)
        
    except Exception as e:
        logger.error(f"Erreur dans dashboard_stats: {str(e)}")
        return Response({
            "error": "Erreur lors de la récupération des statistiques",
            "detail": str(e),
            "consultants_count": 0,
            "appels_total": 0,
            "offres_actives": 0,
            "offres_expirees": 0,
            "validated_matches": 0,
            "matching_success_rate": 0,
            "avg_matching_score": 0,
            "projects_by_domain": {},
            "consultants_by_status": {},
            "consultants_by_expertise": {},
            "documents_count": 0,
            "pending_validations": 0,
            "total_revenue": 0,
            "active_projects": 0,
            "derniers_consultants": [],
            "derniers_appels": []
        }, status=500)


@api_view(['GET'])
def admin_appels_offres(request):
    """Liste tous les appels d'offres"""
    try:
        logger.info("Récupération des appels d'offres - DÉBUT")
        appels = AppelOffre.objects.all().order_by('-date_de_publication', '-created_at')
        logger.info(f"Nombre d'appels trouvés: {appels.count()}")
        
        appels_data = []
        for appel in appels:
            try:
                appel_data = {
                    'id': appel.id,
                    'titre': appel.titre or '',
                    'date_de_publication': appel.date_de_publication.isoformat() if appel.date_de_publication else None,
                    'date_limite': appel.date_limite.isoformat() if appel.date_limite else None,
                    'client': appel.client or '',
                    'type_d_appel_d_offre': appel.type_d_appel_d_offre or '',
                    'description': appel.description or '',
                    'critere_evaluation': appel.critere_evaluation or '',
                    'documents': appel.documents or '',
                    'lien_site': appel.lien_site or '',
                    'created_at': appel.created_at.isoformat() if appel.created_at else None,
                    'updated_at': appel.updated_at.isoformat() if appel.updated_at else None,
                    'is_expired': appel.is_expired,
                    'days_remaining': appel.days_remaining
                }
                appels_data.append(appel_data)
            except Exception as e:
                logger.error(f"Erreur sérialisation appel {appel.id}: {str(e)}")
                continue
        
        logger.info(f"Données sérialisées: {len(appels_data)} appels")
        return Response(appels_data)
    except Exception as e:
        logger.error(f"Erreur dans admin_appels_offres: {str(e)}")
        return Response({
            'error': 'Erreur lors de la récupération des appels d\'offres',
            'detail': str(e)
        }, status=500)


@api_view(['GET', 'PUT', 'DELETE'])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def admin_appel_offre_detail(request, pk):
    """Gère un appel d'offre spécifique"""
    try:
        appel = get_object_or_404(AppelOffre, pk=pk)

        if request.method == 'GET':
            appel_data = {
                'id': appel.id,
                'titre': appel.titre,
                'date_de_publication': appel.date_de_publication.isoformat() if appel.date_de_publication else None,
                'date_limite': appel.date_limite.isoformat() if appel.date_limite else None,
                'client': appel.client,
                'type_d_appel_d_offre': appel.type_d_appel_d_offre,
                'description': appel.description,
                'critere_evaluation': appel.critere_evaluation,
                'documents': appel.documents,
                'lien_site': appel.lien_site,
                'created_at': appel.created_at.isoformat(),
                'updated_at': appel.updated_at.isoformat(),
                'is_expired': appel.is_expired,
                'days_remaining': appel.days_remaining
            }
            
            appel_data['enrichment_details'] = {
                'has_description': bool(appel.description and len(appel.description) > 50),
                'has_criteria': bool(appel.critere_evaluation and len(appel.critere_evaluation) > 20),
                'has_type': bool(appel.type_d_appel_d_offre),
                'structured_criteria': CriteresEvaluation.objects.filter(appel_offre=appel).count()
            }
            
            matching_count = MatchingResult.objects.filter(appel_offre=appel).count()
            validated_matching_count = MatchingResult.objects.filter(appel_offre=appel, is_validated=True).count()
            
            appel_data['matching_stats'] = {
                'total_matches': matching_count,
                'validated_matches': validated_matching_count,
                'has_matches': matching_count > 0
            }
            
            return Response(appel_data)

        elif request.method == 'PUT':
            logger.info(f"Enrichissement de l'appel d'offres {pk}")
            modifiable_fields = ['description', 'critere_evaluation', 'type_d_appel_d_offre']
            update_data = {}
            for field in modifiable_fields:
                if field in request.data:
                    value = request.data[field]
                    if value is not None:
                        update_data[field] = value
            
            if not update_data:
                return Response({
                    'error': 'Aucun champ modifiable fourni',
                    'modifiable_fields': modifiable_fields,
                    'received_fields': list(request.data.keys())
                }, status=status.HTTP_400_BAD_REQUEST)
            
            try:
                with transaction.atomic():
                    for field, value in update_data.items():
                        setattr(appel, field, value)
                    appel.save(update_fields=list(update_data.keys()) + ['updated_at'])
                    logger.info(f"Appel d'offres {pk} enrichi avec succès: {list(update_data.keys())}")
                    
                    response_data = {
                        'id': appel.id,
                        'titre': appel.titre,
                        'date_de_publication': appel.date_de_publication.isoformat() if appel.date_de_publication else None,
                        'date_limite': appel.date_limite.isoformat() if appel.date_limite else None,
                        'client': appel.client,
                        'type_d_appel_d_offre': appel.type_d_appel_d_offre,
                        'description': appel.description,
                        'critere_evaluation': appel.critere_evaluation,
                        'documents': appel.documents,
                        'lien_site': appel.lien_site,
                        'created_at': appel.created_at.isoformat(),
                        'updated_at': appel.updated_at.isoformat(),
                        'is_expired': appel.is_expired,
                        'days_remaining': appel.days_remaining
                    }
                    response_data['message'] = 'Appel d\'offres enrichi avec succès'
                    response_data['updated_fields'] = list(update_data.keys())
                    return Response(response_data)
            except Exception as save_error:
                logger.error(f"Erreur sauvegarde AO {pk}: {str(save_error)}")
                return Response({
                    'error': f'Erreur lors de la sauvegarde: {str(save_error)}'
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        elif request.method == 'DELETE':
            logger.warning(f"Suppression de l'appel d'offres {pk}")
            try:
                with transaction.atomic():
                    matchings_deleted = MatchingResult.objects.filter(appel_offre=appel).delete()[0]
                    criteria_deleted = CriteresEvaluation.objects.filter(appel_offre=appel).delete()[0]
                    notifications_deleted = Notification.objects.filter(related_appel=appel).delete()[0]
                    appel_title = appel.titre
                    appel.delete()
                    logger.info(f"Appel d'offres '{appel_title}' supprimé avec ses relations")
                    return Response({
                        'message': f'Appel d\'offres "{appel_title}" supprimé avec succès',
                        'deleted_relations': {
                            'matchings': matchings_deleted,
                            'criteria': criteria_deleted,
                            'notifications': notifications_deleted
                        }
                    }, status=status.HTTP_204_NO_CONTENT)
            except Exception as delete_error:
                logger.error(f"Erreur suppression AO {pk}: {str(delete_error)}")
                return Response({
                    'error': f'Erreur lors de la suppression: {str(delete_error)}'
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    except Exception as e:
        logger.error(f"Erreur dans admin_appel_offre_detail pour AO {pk}: {str(e)}")
        return Response({
            'error': f'Erreur lors de la gestion de l\'appel d\'offre: {str(e)}'
        }, status=500)


@api_view(['GET'])
def appel_offre_detail(request, pk):
    """
    Vue publique pour récupérer les détails d'un appel d'offre
    """
    try:
        appel = get_object_or_404(AppelOffre, id=pk)
        
        appel_data = {
            'id': appel.id,
            'titre': appel.titre,
            'date_de_publication': appel.date_de_publication.isoformat() if appel.date_de_publication else None,
            'date_limite': appel.date_limite.isoformat() if appel.date_limite else None,
            'client': appel.client,
            'type_d_appel_d_offre': appel.type_d_appel_d_offre,
            'description': appel.description,
            'critere_evaluation': appel.critere_evaluation,
            'documents': appel.documents,
            'lien_site': appel.lien_site,
            'created_at': appel.created_at.isoformat(),
            'updated_at': appel.updated_at.isoformat(),
            'is_expired': appel.is_expired,
            'days_remaining': appel.days_remaining
        }
        
        return Response(appel_data)
        
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des détails de l'AO {pk}: {str(e)}")
        return Response({"error": str(e)}, status=500)


@api_view(['GET', 'POST', 'DELETE'])
def appel_offre_criteres(request, appel_id):
    """
    Gère les critères structurés d'un appel d'offre
    """
    try:
        appel = get_object_or_404(AppelOffre, id=appel_id)

        if request.method == 'GET':
            criteres = CriteresEvaluation.objects.filter(appel_offre=appel).order_by('-poids', 'nom_critere')
            
            criteres_data = []
            for critere in criteres:
                criteres_data.append({
                    'id': critere.id,
                    'nom_critere': critere.nom_critere,
                    'poids': float(critere.poids),
                    'description': critere.description
                })
            
            return Response({
                'criteres': criteres_data,
                'total_count': len(criteres_data)
            })

        elif request.method == 'POST':
            nom_critere = request.data.get('nom_critere', '').strip()
            poids = request.data.get('poids', 1)
            
            if not nom_critere:
                return Response({
                    'error': 'Le nom du critère est requis'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            if CriteresEvaluation.objects.filter(
                appel_offre=appel, 
                nom_critere__iexact=nom_critere
            ).exists():
                return Response({
                    'error': 'Un critère avec ce nom existe déjà'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            critere = CriteresEvaluation.objects.create(
                appel_offre=appel,
                nom_critere=nom_critere,
                poids=poids,
                description=request.data.get('description', '')
            )
            
            return Response({
                'id': critere.id,
                'nom_critere': critere.nom_critere,
                'poids': float(critere.poids),
                'description': critere.description
            }, status=201)

        elif request.method == 'DELETE':
            deleted_count, _ = CriteresEvaluation.objects.filter(appel_offre=appel).delete()
            return Response({
                'message': f'{deleted_count} critères supprimés',
                'appel_offre_id': appel_id,
                'deleted_count': deleted_count
            }, status=200)
            
    except Exception as e:
        logger.error(f"Erreur dans appel_offre_criteres pour AO {appel_id}: {str(e)}")
        return Response({
            'error': f'Erreur lors de la gestion des critères: {str(e)}'
        }, status=500)


@api_view(['GET'])
def appels_offres_stats(request):
    """
    Statistiques sur les appels d'offres scrapés
    """
    try:
        from django.db.models import Count, Q
        from django.utils import timezone
        
        total_appels = AppelOffre.objects.count()
        
        now = timezone.now().date()
        appels_actifs = AppelOffre.objects.filter(
            Q(date_limite__gte=now) | Q(date_limite__isnull=True)
        ).count()
        
        appels_expires = AppelOffre.objects.filter(date_limite__lt=now).count()
        
        appels_enrichis = AppelOffre.objects.filter(
            description__isnull=False,
            critere_evaluation__isnull=False
        ).exclude(description='').exclude(critere_evaluation='').count()
        
        appels_avec_criteres = AppelOffre.objects.annotate(
            criteria_count=Count('criteres')
        ).filter(criteria_count__gt=0).count()
        
        stats_par_type = AppelOffre.objects.values('type_d_appel_d_offre').annotate(
            count=Count('id')
        ).order_by('-count')
        
        stats_par_client = AppelOffre.objects.values('client').annotate(
            count=Count('id')
        ).order_by('-count')[:10]
        
        week_ago = now - timedelta(days=7)
        appels_recents = AppelOffre.objects.filter(created_at__gte=week_ago).count()
        
        return Response({
            'totals': {
                'total_appels': total_appels,
                'appels_actifs': appels_actifs,
                'appels_expires': appels_expires,
                'appels_enrichis': appels_enrichis,
                'appels_avec_criteres': appels_avec_criteres,
                'appels_recents': appels_recents
            },
            'percentages': {
                'taux_enrichissement': (appels_enrichis / total_appels * 100) if total_appels > 0 else 0,
                'taux_criteres_structures': (appels_avec_criteres / total_appels * 100) if total_appels > 0 else 0,
                'taux_actifs': (appels_actifs / total_appels * 100) if total_appels > 0 else 0
            },
            'repartition_types': list(stats_par_type),
            'top_clients': list(stats_par_client)
        })
        
    except Exception as e:
        logger.error(f"Erreur dans appels_offres_stats: {str(e)}")
        return Response({
            'error': f'Erreur lors du calcul des statistiques: {str(e)}'
        }, status=500)


@api_view(['POST'])
def bulk_enrich_appels_offres(request):
    """
    Enrichissement en lot des appels d'offres
    """
    try:
        appel_ids = request.data.get('appel_ids', [])
        enrichment_data = request.data.get('enrichment_data', {})
        
        if not appel_ids:
            return Response({
                'error': 'Liste des IDs d\'appels d\'offres requise'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        allowed_fields = ['type_d_appel_d_offre']
        update_data = {k: v for k, v in enrichment_data.items() if k in allowed_fields}
        
        if not update_data:
            return Response({
                'error': 'Aucune donnée d\'enrichissement valide fournie',
                'allowed_fields': allowed_fields
            }, status=status.HTTP_400_BAD_REQUEST)
        
        updated_count = AppelOffre.objects.filter(id__in=appel_ids).update(**update_data)
        
        logger.info(f"Enrichissement en lot: {updated_count} appels d'offres mis à jour")
        
        return Response({
            'message': f'{updated_count} appels d\'offres enrichis avec succès',
            'updated_count': updated_count,
            'updated_fields': list(update_data.keys())
        })
        
    except Exception as e:
        logger.error(f"Erreur dans bulk_enrich_appels_offres: {str(e)}")
        return Response({
            'error': f'Erreur lors de l\'enrichissement en lot: {str(e)}'
        }, status=500)


@api_view(['GET', 'PUT', 'DELETE'])
def critere_detail(request, critere_id):
    """
    Modifie ou supprime un critère spécifique
    """
    try:
        critere = get_object_or_404(CriteresEvaluation, id=critere_id)
        
        if request.method == 'GET':
            return Response({
                'id': critere.id,
                'nom_critere': critere.nom_critere,
                'poids': float(critere.poids),
                'description': critere.description,
                'appel_offre_id': critere.appel_offre.id
            })
        
        elif request.method == 'PUT':
            serializer = CriteresEvaluationSerializer(critere, data=request.data, partial=True)
            if serializer.is_valid():
                updated_critere = serializer.save()
                logger.info(f"Critère {critere_id} modifié: {updated_critere.nom_critere}")
                return Response({
                    'id': updated_critere.id,
                    'nom_critere': updated_critere.nom_critere,
                    'poids': float(updated_critere.poids),
                    'description': updated_critere.description
                })
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
                
        elif request.method == 'DELETE':
            critere_name = critere.nom_critere
            appel_offre_id = critere.appel_offre.id
            critere.delete()
            
            logger.info(f"Critère '{critere_name}' supprimé de l'AO {appel_offre_id}")
            return Response({
                'message': f'Critère "{critere_name}" supprimé avec succès'
            }, status=status.HTTP_204_NO_CONTENT)
            
    except Exception as e:
        logger.error(f"Erreur dans critere_detail pour critère {critere_id}: {str(e)}")
        return Response({
            'error': f'Erreur lors de la gestion du critère: {str(e)}'
        }, status=500)


@api_view(['GET'])
def consultant_data(request, consultant_id):
    """Récupère les données d'un consultant"""
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        competences = Competence.objects.filter(consultant=consultant)
        competences_list = [c.nom_competence for c in competences]
        return Response({
            "firstName": consultant.prenom,
            "lastName": consultant.nom,
            "email": consultant.user.email if hasattr(consultant, 'user') and consultant.user else consultant.email,
            "phone": consultant.telephone,
            "country": consultant.pays,
            "city": consultant.ville,
            "startAvailability": consultant.date_debut_dispo,
            "endAvailability": consultant.date_fin_dispo,
            "skills": ", ".join(competences_list),
            "expertise": consultant.expertise,
            "domaine_principal": consultant.domaine_principal,
            "specialite": consultant.specialite,
            "cvFilename": consultant.cv.name.split('/')[-1] if consultant.cv else None
        })
    except Exception as e:
        logger.error(f"Erreur récupération consultant {consultant_id}: {e}")
        return Response({"error": f"Erreur lors de la récupération des données: {str(e)}"}, status=500)


@api_view(['PUT'])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def update_consultant_profile(request, consultant_id):
    """Met à jour le profil d'un consultant"""
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        data = {}
        updated_fields = []
        
        field_mapping = {
            'firstName': 'prenom',
            'lastName': 'nom',
            'email': 'email',
            'phone': 'telephone',
            'country': 'pays',
            'city': 'ville',
            'startAvailability': 'date_debut_dispo',
            'endAvailability': 'date_fin_dispo',
            'domaine_principal': 'domaine_principal',
            'specialite': 'specialite',
            'expertise': 'expertise'
        }
        
        for frontend_field, backend_field in field_mapping.items():
            if frontend_field in request.data:
                value = request.data[frontend_field]
                if value is not None and value != '':
                    data[backend_field] = value
                    updated_fields.append(backend_field)
        
        if 'photo' in request.FILES:
            data['photo'] = request.FILES['photo']
            updated_fields.append('photo')
        if 'cv' in request.FILES:
            data['cv'] = request.FILES['cv']
            updated_fields.append('cv')
        
        serializer = ConsultantSerializer(consultant, data=data, partial=True)
        if serializer.is_valid():
            updated_consultant = serializer.save()
            if 'email' in data and consultant.user:
                try:
                    consultant.user.email = data['email']
                    consultant.user.username = data['email']
                    consultant.user.save()
                except Exception as user_error:
                    logger.error(f"Erreur mise à jour utilisateur: {user_error}")
            
            competences = Competence.objects.filter(consultant=updated_consultant)
            competences_list = [c.nom_competence for c in competences]
            
            return Response({
                "success": True,
                "message": "Profil mis à jour avec succès",
                "data": {
                    "firstName": updated_consultant.prenom,
                    "lastName": updated_consultant.nom,
                    "email": updated_consultant.email,
                    "phone": updated_consultant.telephone,
                    "country": updated_consultant.pays,
                    "city": updated_consultant.ville,
                    "startAvailability": updated_consultant.date_debut_dispo,
                    "endAvailability": updated_consultant.date_fin_dispo,
                    "expertise": updated_consultant.expertise,
                    "domaine_principal": updated_consultant.domaine_principal,
                    "specialite": updated_consultant.specialite,
                    "skills": ", ".join(competences_list),
                    "cvFilename": updated_consultant.cv.name.split('/')[-1] if updated_consultant.cv else None,
                    "photo": updated_consultant.photo.url if updated_consultant.photo else None
                }
            }, status=200)
        else:
            return Response({
                "success": False,
                "errors": serializer.errors,
                "message": "Erreurs de validation"
            }, status=400)
    except Exception as e:
        logger.error(f"Erreur mise à jour profil: {str(e)}")
        return Response({
            "success": False,
            "error": str(e)
        }, status=500)


@api_view(['GET'])
def consultant_missions(request, consultant_id):
    """Récupère les missions d'un consultant"""
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        validated_matches = MatchingResult.objects.filter(
            consultant=consultant,
            is_validated=True
        ).select_related('appel_offre')
        
        missions = []
        for match in validated_matches:
            try:
                appel_offre = match.appel_offre
                mission_data = {
                    'id': f"match_{match.id}",
                    'appel_offre_id': appel_offre.id,
                    'nom_projet': getattr(appel_offre, 'titre', 'Projet sans nom'),
                    'client': getattr(appel_offre, 'client', 'Client non spécifié'),
                    'description': getattr(appel_offre, 'description', ''),
                    'date_debut': appel_offre.date_de_publication.isoformat() if getattr(appel_offre, 'date_de_publication', None) else None,
                    'date_fin': appel_offre.date_limite.isoformat() if getattr(appel_offre, 'date_limite', None) else None,
                    'score': float(match.score),
                    'date_validation': match.created_at.isoformat(),
                    'statut': 'Matching validé',
                    'type': 'matching'
                }
                missions.append(mission_data)
            except Exception as match_error:
                logger.error(f"Erreur match {match.id}: {str(match_error)}")
                continue
        
        missions.sort(key=lambda x: x.get('date_validation', ''), reverse=True)
        return Response({
            "success": True,
            "missions": missions,
            "total_count": len(missions),
            "stats": {
                "direct_missions": 0,
                "validated_matches": validated_matches.count(),
                "total": len(missions)
            }
        })
    except Exception as e:
        logger.error(f"Erreur missions: {str(e)}")
        return Response({
            "success": False,
            "error": str(e),
            "missions": [],
            "total_count": 0
        }, status=500)


@api_view(['GET'])
def consultant_notifications(request, consultant_id):
    """Récupère les notifications d'un consultant"""
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        notifications = Notification.objects.filter(consultant=consultant).order_by('-created_at')
        
        results = []
        for notif in notifications:
            results.append({
                'id': notif.id,
                'type': notif.type,
                'title': notif.title,
                'content': notif.content,
                'is_read': notif.is_read,
                'created_at': notif.created_at.isoformat(),
                'appel_offre_id': notif.related_appel.id if notif.related_appel else None,
                'appel_offre_nom': getattr(notif.related_appel, 'titre', None) if notif.related_appel else None,
                'match_id': notif.related_match.id if notif.related_match else None,
                'score': float(notif.related_match.score) if notif.related_match else None,
            })
        
        unread_count = notifications.filter(is_read=False).count()
        
        return Response({
            'success': True,
            'notifications': results,
            'unread_count': unread_count,
            'total_count': len(results)
        })
    except Exception as e:
        logger.error(f"Erreur notifications: {str(e)}")
        return Response({
            'success': False,
            'error': str(e),
            'notifications': [],
            'unread_count': 0
        }, status=500)


@api_view(['PUT'])
def mark_notification_read(request, notification_id):
    """Marque une notification comme lue"""
    try:
        notification = get_object_or_404(Notification, id=notification_id)
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=['is_read'])
            logger.info(f"✅ Notification {notification_id} marquée comme lue")
        return Response({
            'success': True,
            'message': 'Notification marquée comme lue',
            'notification_id': notification_id
        })
    except Exception as e:
        logger.error(f"❌ Erreur lors du marquage de la notification {notification_id}: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['PUT'])
def validate_match(request, match_id):
    """Valide un matching"""
    try:
        match = get_object_or_404(MatchingResult, id=match_id)
        consultant = match.consultant
        appel_offre = match.appel_offre

        was_validated = match.is_validated
        match.is_validated = not match.is_validated
        match.save()

        notification_created = False
        mission_created = False
        
        if not was_validated and match.is_validated:
            logger.info(f"🎯 Validation d'un matching pour {consultant.nom} {consultant.prenom}")
            
            try:
                from .models import Notification
                title = f"🎉 Mission confirmée : {getattr(appel_offre, 'titre', 'Nouvelle mission')}"
                content = f"Félicitations ! Votre profil a été sélectionné pour la mission '{getattr(appel_offre, 'titre', 'la mission')}' chez {getattr(appel_offre, 'client', 'le client')}. Score de matching: {float(match.score):.1f}%."
                
                notification = Notification.objects.create(
                    consultant=consultant,
                    type="MATCH_VALID",
                    title=title,
                    content=content,
                    priority="HIGH",
                    related_appel=appel_offre,
                    related_match=match,
                    is_read=False
                )
                notification_created = True
                logger.info(f"✅ Notification créée: ID {notification.id}")
            except Exception as notif_error:
                logger.error(f"❌ Erreur création notification: {str(notif_error)}")

        elif was_validated and not match.is_validated:
            try:
                from .models import Notification
                title = f"ℹ️ Statut de mission mis à jour"
                content = f"Le statut de votre candidature pour la mission '{getattr(appel_offre, 'titre', 'la mission')}' a été mis à jour."
                
                notification = Notification.objects.create(
                    consultant=consultant,
                    type="MISSION_UPDATE",
                    title=title,
                    content=content,
                    priority="NORMAL",
                    related_appel=appel_offre,
                    related_match=match,
                    is_read=False
                )
                notification_created = True
                logger.info(f"✅ Notification d'invalidation créée")
            except Exception as notif_error:
                logger.error(f"❌ Erreur notification invalidation: {str(notif_error)}")

        return Response({
            'success': True,
            'is_validated': match.is_validated,
            'mission_created': mission_created,
            'notification_created': notification_created,
            'message': f"Statut de validation mis à jour avec succès: {'validé' if match.is_validated else 'non validé'}"
        })
    except Exception as e:
        logger.error(f"❌ Erreur lors de la validation du matching {match_id}: {str(e)}")
        return Response({
            'success': False,
            'error': f"Erreur lors de la validation: {str(e)}"
        }, status=500)


@api_view(['GET'])
def validated_matches(request):
    """Récupère la liste des matchings validés"""
    try:
        matches = MatchingResult.objects.filter(is_validated=True).select_related('consultant', 'appel_offre')
        data = []
        for match in matches:
            data.append({
                'id': match.id,
                'consultant_id': match.consultant.id,
                'consultant_name': f"{match.consultant.prenom} {match.consultant.nom}",
                'appel_offre_id': match.appel_offre.id,
                'appel_offre_name': getattr(match.appel_offre, 'titre', 'Titre non défini'),
                'client': match.appel_offre.client,
                'score': float(match.score),
                'date_validation': match.created_at,
                'domaine_principal': match.consultant.domaine_principal
            })
        return Response(data)
    except Exception as e:
        logger.error(f"Erreur dans validated_matches: {str(e)}")
        return Response({"error": str(e)}, status=500)


@api_view(['GET'])
def validated_matches_updated(request):
    """
    Récupère la liste des matchings validés - COMPATIBLE NOUVEAU MODÈLE
    """
    try:
        matches = MatchingResult.objects.filter(is_validated=True).select_related('consultant', 'appel_offre')

        data = []
        for match in matches:
            appel_offre = match.appel_offre
            
            data.append({
                'id': match.id,
                'consultant_id': match.consultant.id,
                'consultant_name': f"{match.consultant.prenom} {match.consultant.nom}",
                'appel_offre_id': appel_offre.id,
                'appel_offre_name': appel_offre.titre,
                'client': appel_offre.client or "Client non spécifié",
                'score': float(match.score),
                'date_validation': match.created_at,
                'domaine_principal': match.consultant.domaine_principal,
                'consultant_expertise': match.consultant.expertise,
                'email': match.consultant.email,
                'is_scraped_offer': True,
                'source_type': 'scraped',
                'date_de_publication': appel_offre.date_de_publication.isoformat() if appel_offre.date_de_publication else None,
                'date_limite': appel_offre.date_limite.isoformat() if appel_offre.date_limite else None,
                'is_expired': appel_offre.is_expired,
                'days_remaining': appel_offre.days_remaining
            })

        return Response(data)
    except Exception as e:
        logger.error(f"Erreur dans validated_matches_updated: {str(e)}")
        return Response({"error": str(e)}, status=500)


# ==========================================
# FONCTIONS DE CALCUL POUR LE MATCHING
# ==========================================

_score_cache = {}

def get_cache_key(consultant_id, appel_offre_id):
    return f"{consultant_id}_{appel_offre_id}"


def calculate_date_match_score_updated(consultant, appel_offre):
    try:
        cache_key = f"date_{get_cache_key(consultant.id, appel_offre.id)}"
        if cache_key in _score_cache:
            return _score_cache[cache_key]
        
        if not appel_offre.date_limite:
            logger.warning(f"Pas de date limite pour l'appel d'offre {appel_offre.id}")
            return 50
        
        if not consultant.date_debut_dispo or not consultant.date_fin_dispo:
            logger.warning(f"Dates de disponibilité manquantes pour consultant {consultant.id}")
            return 0
        
        date_limite = appel_offre.date_limite
        estimated_project_start = date_limite - timedelta(days=30)
        estimated_project_end = date_limite + timedelta(days=60)
        
        consultant_start = consultant.date_debut_dispo
        consultant_end = consultant.date_fin_dispo
        
        if consultant_end < estimated_project_start or consultant_start > estimated_project_end:
            buffer_days = 15
            if consultant_end < estimated_project_start:
                days_gap = (estimated_project_start - consultant_end).days
                if days_gap <= buffer_days:
                    score = max(0, 25 * (1 - days_gap / buffer_days))
                    _score_cache[cache_key] = score
                    return score
            else:
                days_gap = (consultant_start - estimated_project_end).days
                if days_gap <= buffer_days:
                    score = max(0, 25 * (1 - days_gap / buffer_days))
                    _score_cache[cache_key] = score
                    return score
            _score_cache[cache_key] = 0
            return 0
        
        if consultant_start <= estimated_project_start and consultant_end >= estimated_project_end:
            score = 100
            _score_cache[cache_key] = score
            return score
        
        total_project_days = (estimated_project_end - estimated_project_start).days + 1
        if total_project_days <= 0:
            _score_cache[cache_key] = 50
            return 50
        
        overlap_start = max(consultant_start, estimated_project_start)
        overlap_end = min(consultant_end, estimated_project_end)
        overlap_days = (overlap_end - overlap_start).days + 1
        coverage_percentage = (overlap_days / total_project_days) * 100
        
        if coverage_percentage >= 80:
            adjusted_score = 85 + (coverage_percentage - 80) / 2
        else:
            adjusted_score = coverage_percentage * 0.85
        
        score = min(100, adjusted_score)
        _score_cache[cache_key] = score
        return score
    except Exception as e:
        logger.error(f"Erreur lors du calcul du score de date: {str(e)}")
        return 0


def detect_domain_from_description(description):
    if not description:
        return 'DIGITAL', 0
    description_lower = description.lower()
    domain_scores = {'DIGITAL': 0, 'FINANCE': 0, 'ENERGIE': 0, 'INDUSTRIE': 0}
    for domain, skills_list in ALL_SKILLS.items():
        for skill in skills_list:
            skill_lower = skill.lower()
            if skill_lower in description_lower:
                domain_scores[domain] += 1
    domain_keywords = {
        'DIGITAL': ['digital', 'numérique', 'informatique', 'web', 'mobile', 'logiciel', 'application', 'système', 'technologie', 'développement'],
        'FINANCE': ['finance', 'financier', 'banque', 'bancaire', 'comptabilité', 'audit', 'budget', 'investissement', 'crédit'],
        'ENERGIE': ['énergie', 'énergétique', 'électricité', 'solaire', 'éolien', 'pétrole', 'gaz', 'renouvelable', 'transition'],
        'INDUSTRIE': ['industrie', 'industriel', 'usine', 'production', 'fabrication', 'manufacture', 'mécanique', 'mines']
    }
    for domain, keywords in domain_keywords.items():
        for keyword in keywords:
            if keyword in description_lower:
                domain_scores[domain] += 2
    best_domain = max(domain_scores.items(), key=lambda x: x[1])
    return best_domain[0], best_domain[1]


def calculate_skills_match_score_updated(consultant, appel_offre):
    try:
        cache_key = get_cache_key(consultant.id, appel_offre.id)
        if cache_key in _score_cache:
            return _score_cache[cache_key]
        
        consultant_skills = list(Competence.objects.filter(consultant=consultant).values_list('nom_competence', 'niveau'))
        skills_dict = {skill_name.lower(): niveau for skill_name, niveau in consultant_skills}
        
        if not consultant_skills:
            logger.warning(f"Le consultant {consultant.id} n'a aucune compétence définie")
            _score_cache[cache_key] = 10
            return 10
        
        detected_domain, domain_confidence = detect_domain_from_description(appel_offre.description)
        domain_score = 0
        if consultant.domaine_principal == detected_domain:
            domain_score = 15
        elif domain_confidence > 0:
            domain_score = min(12, 15 * (domain_confidence / 10))
        else:
            domain_score = 8
        
        expertise_score = 0
        if consultant.expertise == "Expert" or consultant.expertise == "Senior":
            expertise_score = 15
        elif consultant.expertise == "Intermédiaire":
            expertise_score = 10
        else:
            expertise_score = 5
        
        skills_score = 0
        project_criteria = CriteresEvaluation.objects.filter(appel_offre=appel_offre)
        
        if project_criteria.exists():
            logger.info(f"Utilisation des critères structurés pour l'AO {appel_offre.id}")
            total_weight = float(sum(float(criteria.poids) for criteria in project_criteria))
            weighted_score = 0
            if total_weight > 0:
                for criteria in project_criteria:
                    normalized_weight = float(float(criteria.poids) / total_weight) * 70.0
                    keyword = criteria.nom_critere.lower()
                    best_match_score = 0
                    for skill_name, niveau in skills_dict.items():
                        match_score = get_competence_similarity(keyword, skill_name)
                        if match_score > 0:
                            match_score *= (0.7 + 0.3 * (niveau / 5))
                            best_match_score = max(best_match_score, match_score)
                    weighted_score += normalized_weight * best_match_score
                skills_score = min(70, weighted_score)
        else:
            logger.info(f"Analyse basée sur la description pour l'AO {appel_offre.id}")
            if appel_offre.description:
                mentioned_skills = extract_skills_from_description(appel_offre.description)
                if len(mentioned_skills) >= 3:
                    skills_score = calculate_alternative_score_updated(mentioned_skills, skills_dict)
                else:
                    skills_score = calculate_alternative_score_updated(mentioned_skills, skills_dict)
            else:
                skills_score = 25
        
        final_score = domain_score + expertise_score + skills_score
        if final_score > 70:
            final_score = final_score * 1.1
            final_score = min(100, final_score)
        if final_score < 15:
            final_score = 15
        
        _score_cache[cache_key] = final_score
        logger.info(f"Score final pour consultant {consultant.id}: {final_score:.2f}%")
        return final_score
    except Exception as e:
        logger.error(f"Erreur lors du calcul du score de compétences: {str(e)}")
        return 20


def extract_skills_from_description(description):
    if not description:
        return []
    description_lower = description.lower()
    found_skills = []
    for domain, skills_list in ALL_SKILLS.items():
        for skill in skills_list:
            skill_lower = skill.lower()
            if skill_lower in description_lower:
                found_skills.append(skill_lower)
    technical_terms = [
        'gestion', 'analyse', 'conseil', 'audit', 'formation', 'expertise',
        'développement', 'conception', 'mise en œuvre', 'optimisation',
        'stratégie', 'planification', 'coordination', 'supervision'
    ]
    for term in technical_terms:
        if term in description_lower:
            found_skills.append(term)
    return list(set(found_skills))


def calculate_alternative_score_updated(mentioned_skills, consultant_skills_dict):
    try:
        if not mentioned_skills:
            return 35
        matched_count = 0
        matched_skills = set()
        for keyword in mentioned_skills:
            best_match_score = 0
            for skill_name, niveau in consultant_skills_dict.items():
                if keyword == skill_name:
                    match_score = 1.0
                elif keyword in skill_name or skill_name in keyword:
                    match_score = 0.8
                else:
                    match_score = get_competence_similarity(keyword, skill_name)
                if match_score > 0:
                    match_score *= (0.6 + 0.4 * (niveau / 5))
                    best_match_score = max(best_match_score, match_score)
            if best_match_score > 0:
                matched_count += best_match_score
                matched_skills.add(keyword)
        match_ratio = matched_count / len(mentioned_skills) if mentioned_skills else 0
        skills_score = min(70, 70 * match_ratio)
        logger.info(f"Score par analyse alternative: {skills_score:.2f}%")
        return skills_score
    except Exception as e:
        logger.error(f"Erreur dans le calcul alternatif: {str(e)}")
        return 35


def get_competence_similarity(comp1, comp2):
    import re
    comp1 = comp1.lower()
    comp2 = comp2.lower()
    if comp1 == comp2:
        return 1.0
    if comp1 in comp2 or comp2 in comp1:
        ratio = min(len(comp1), len(comp2)) / max(len(comp1), len(comp2))
        return 0.8 * ratio
    base_comp1 = re.sub(r'\s+\d+(\.\d+)*', '', comp1)
    base_comp2 = re.sub(r'\s+\d+(\.\d+)*', '', comp2)
    if base_comp1 == base_comp2:
        return 0.9
    tokens1 = set(re.findall(r'\b\w+\b', comp1))
    tokens2 = set(re.findall(r'\b\w+\b', comp2))
    if not tokens1 or not tokens2:
        return 0
    common_tokens = tokens1.intersection(tokens2)
    if common_tokens:
        jaccard = len(common_tokens) / len(tokens1.union(tokens2))
        return 0.6 * jaccard
    return 0


# ==========================================
# ENDPOINTS DE RÉINITIALISATION DE MOT DE PASSE
# ==========================================

@api_view(['POST'])
def request_password_reset(request):
    """Endpoint pour demander la réinitialisation du mot de passe"""
    try:
        email = request.data.get('email')
        if not email:
            return Response({"error": "Email requis"}, status=400)
        
        if '@' not in email or len(email) < 5:
            return Response({"error": "Format d'email invalide"}, status=400)
        
        logger.info(f"Demande de réinitialisation pour: {email}")
        
        try:
            user = User.objects.filter(email__iexact=email).first()
            if not user:
                logger.info(f"Aucun utilisateur trouvé avec l'email: {email}")
                return Response({
                    "success": True,
                    "message": "Si l'adresse email est associée à un compte, un email de réinitialisation a été envoyé."
                })
            logger.info(f"Utilisateur trouvé: {user.username} (ID: {user.id})")
        except Exception as e:
            logger.error(f"Erreur lors de la recherche de l'utilisateur: {str(e)}")
            return Response({
                "success": True,
                "message": "Si l'adresse email est associée à un compte, un email de réinitialisation a été envoyé."
            })

        try:
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            logger.info(f"Token généré - UID: {uid}, Token (premier 10 car.): {token[:10]}...")
        except Exception as e:
            logger.error(f"Erreur lors de la génération du token: {str(e)}")
            return Response({
                "error": "Erreur lors de la génération du token de réinitialisation"
            }, status=500)

        try:
            frontend_origin = request.headers.get('Origin') or request.headers.get('Referer')
            if frontend_origin:
                if '//' in frontend_origin:
                    frontend_origin = '://'.join(frontend_origin.split('://')[:-1] + [frontend_origin.split('://')[-1].split('/')[0]])
            else:
                frontend_origin = getattr(settings, 'FRONTEND_URL', 'http://localhost:5173')
            reset_url = f"{frontend_origin}/reset-password/{uid}/{token}"
            logger.info(f"URL de réinitialisation générée: {reset_url}")
        except Exception as e:
            logger.error(f"Erreur construction URL: {str(e)}")
            return Response({
                "error": "Erreur lors de la construction du lien de réinitialisation"
            }, status=500)

        try:
            result = send_password_reset_email(user, reset_url)
            if result:
                logger.info(f"Email de réinitialisation envoyé avec succès à {user.email}")
                return Response({
                    "success": True,
                    "message": "Email de réinitialisation envoyé avec succès."
                })
            else:
                logger.error(f"Échec de l'envoi d'email à {user.email}")
                return Response({
                    "success": True,
                    "message": "Si l'adresse email est associée à un compte, un email de réinitialisation a été envoyé."
                })
        except Exception as e:
            logger.error(f"Erreur lors de l'envoi d'email: {str(e)}")
            return Response({
                "success": True,
                "message": "Si l'adresse email est associée à un compte, un email de réinitialisation a été envoyé."
            })
    except Exception as e:
        logger.error(f"Erreur critique lors de la demande de réinitialisation: {str(e)}")
        return Response({
            "error": "Une erreur s'est produite lors de la demande de réinitialisation."
        }, status=500)


@api_view(['POST'])
def validate_reset_token(request):
    """Endpoint pour valider un token de réinitialisation"""
    try:
        uid = request.data.get('uid')
        token = request.data.get('token')
        logger.info(f"Validation de token - UID: {uid}, Token fourni: {token is not None}")
        if not all([uid, token]):
            return Response({
                "valid": False,
                "error": "UID et token requis"
            }, status=400)

        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            logger.info(f"UID décodé avec succès: {user_id}")
        except Exception as decode_error:
            logger.error(f"Erreur décodage UID '{uid}': {str(decode_error)}")
            return Response({
                "valid": False,
                "error": "Format UID invalide"
            })
        
        try:
            user = User.objects.get(pk=user_id)
            logger.info(f"Utilisateur trouvé: {user.username} (ID: {user.id})")
        except User.DoesNotExist:
            logger.error(f"Utilisateur non trouvé avec ID: {user_id}")
            return Response({
                "valid": False,
                "error": "Utilisateur non trouvé"
            })
        except Exception as user_error:
            logger.error(f"Erreur lors de la récupération de l'utilisateur: {str(user_error)}")
            return Response({
                "valid": False,
                "error": "Erreur de récupération utilisateur"
            })
            
        try:
            is_valid = default_token_generator.check_token(user, token)
            logger.info(f"Résultat validation token pour {user.email}: {is_valid}")
            if is_valid:
                return Response({
                    "valid": True,
                    "user_email": user.email,
                    "user_id": user.id,
                    "message": "Token valide"
                })
            else:
                logger.warning(f"Token invalide pour l'utilisateur {user.email}")
                return Response({
                    "valid": False,
                    "error": "Le lien de réinitialisation est invalide ou a expiré"
                })
        except Exception as token_error:
            logger.error(f"Erreur lors de la vérification du token: {str(token_error)}")
            return Response({
                "valid": False,
                "error": "Erreur de validation du token"
            })
    except Exception as e:
        logger.error(f"Erreur critique lors de la validation du token: {str(e)}")
        return Response({
            "valid": False,
            "error": "Erreur de validation du token"
        }, status=500)


@api_view(['POST'])
def reset_password(request):
    """Endpoint pour réinitialiser le mot de passe"""
    try:
        uid = request.data.get('uid')
        token = request.data.get('token')
        new_password = request.data.get('new_password')
        logger.info(f"Réinitialisation mot de passe - UID: {uid}, Token fourni: {token is not None}")
        if not all([uid, token, new_password]):
            return Response({
                "error": "Tous les champs sont requis (uid, token, new_password)"
            }, status=400)
        if len(new_password) < 8:
            return Response({
                "error": "Le mot de passe doit contenir au moins 8 caractères"
            }, status=400)

        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            logger.info(f"UID décodé: {user_id}")
        except Exception as decode_error:
            logger.error(f"Erreur décodage UID: {str(decode_error)}")
            return Response({
                "error": "Format UID invalide"
            }, status=400)
        
        try:
            user = User.objects.get(pk=user_id)
            logger.info(f"Utilisateur trouvé: {user.username} (ID: {user.id})")
        except User.DoesNotExist:
            logger.error(f"Utilisateur non trouvé avec ID: {user_id}")
            return Response({
                "error": "Utilisateur non trouvé"
            }, status=400)

        try:
            if not default_token_generator.check_token(user, token):
                logger.warning(f"Token invalide pour l'utilisateur {user.id}")
                return Response({
                    "error": "Le lien de réinitialisation est invalide ou a expiré"
                }, status=400)
        except Exception as token_error:
            logger.error(f"Erreur validation token: {str(token_error)}")
            return Response({
                "error": "Erreur de validation du token"
            }, status=400)

        try:
            user.set_password(new_password)
            user.save()
            logger.info(f"Mot de passe réinitialisé avec succès pour {user.email}")
            return Response({
                "success": True,
                "message": "Mot de passe réinitialisé avec succès",
                "user_email": user.email
            })
        except Exception as save_error:
            logger.error(f"Erreur lors de la sauvegarde du mot de passe: {str(save_error)}")
            return Response({
                "error": "Erreur lors de la sauvegarde du nouveau mot de passe"
            }, status=500)
    except Exception as e:
        logger.error(f"Erreur critique lors de la réinitialisation: {str(e)}")
        return Response({
            "error": "Une erreur s'est produite lors de la réinitialisation du mot de passe"
        }, status=500)


def send_password_reset_email(user, reset_url):
    """Envoie un email de réinitialisation de mot de passe"""
    try:
        subject = "Réinitialisation de votre mot de passe - Plateforme Richat"
        html_message = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #1e40af; margin-bottom: 10px;">Réinitialisation de mot de passe</h1>
                    <p style="color: #666; font-size: 16px;">Plateforme Richat - Espace Consultant</p>
                </div>
                <div style="background: #f8fafc; padding: 20px; border-radius: 8px; margin-bottom: 20px;">
                    <p style="margin: 0 0 15px 0;">Bonjour <strong>{user.get_full_name() or user.username}</strong>,</p>
                    <p style="margin: 0 0 15px 0;">Vous avez demandé la réinitialisation de votre mot de passe pour votre compte consultant sur la plateforme Richat.</p>
                    <p style="margin: 0 0 20px 0;">Cliquez sur le bouton ci-dessous pour créer un nouveau mot de passe :</p>
                    <div style="text-align: center; margin: 25px 0;">
                        <a href="{reset_url}" style="background-color: #1e40af; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; font-weight: bold; display: inline-block;">
                            Réinitialiser mon mot de passe
                        </a>
                    </div>
                    <p style="margin: 20px 0 10px 0; font-size: 14px; color: #666;">Si le bouton ne fonctionne pas, copiez et collez ce lien dans votre navigateur :</p>
                    <p style="margin: 0; font-size: 12px; word-break: break-all; color: #1e40af;">{reset_url}</p>
                </div>
                <div style="border-top: 1px solid #e5e7eb; padding-top: 20px; font-size: 12px; color: #666;">
                    <p style="margin: 0 0 10px 0;"><strong>Important :</strong></p>
                    <ul style="margin: 0; padding-left: 20px;">
                        <li>Ce lien est valide pendant 24 heures</li>
                        <li>Si vous n'avez pas demandé cette réinitialisation, ignorez cet email</li>
                        <li>Pour votre sécurité, ne partagez jamais ce lien</li>
                    </ul>
                    <p style="margin: 20px 0 0 0; text-align: center;">Équipe Richat<br><a href="mailto:support@richat.mr" style="color: #1e40af;">support@richat.mr</a></p>
                </div>
            </div>
        </body>
        </html>
        """
        plain_message = f"""
        Bonjour {user.get_full_name() or user.username},
        Vous avez demandé la réinitialisation de votre mot de passe pour votre compte consultant sur la plateforme Richat.
        Cliquez sur ce lien pour créer un nouveau mot de passe : {reset_url}
        Ce lien est valide pendant 24 heures.
        Si vous n'avez pas demandé cette réinitialisation, ignorez cet email.
        Équipe Richat - support@richat.mr
        """
        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@richat.mr')
        result = send_mail(
            subject=subject,
            message=plain_message,
            html_message=html_message,
            from_email=from_email,
            recipient_list=[user.email],
            fail_silently=False,
        )
        logger.info(f"Email envoyé à {user.email} - Résultat: {result}")
        return result > 0
    except Exception as e:
        logger.error(f"Erreur lors de l'envoi de l'email: {str(e)}")
        return False


@api_view(['POST'])
def consultant_register_corrected(request):
    """Enregistre un nouveau consultant"""
    try:
        logger.info("Données reçues pour l'inscription:", request.data)
        email = request.data.get('email')
        nom = request.data.get('nom') or 'Consultant'
        prenom = request.data.get('prenom') or ''
        password = request.data.get('password') or 'consultant123'
        domaine_principal = request.data.get('domaine_principal') or 'DIGITAL'

        existing_user = User.objects.filter(username=email).first()
        if existing_user:
            has_consultant = Consultant.objects.filter(user=existing_user).exists()
            if has_consultant:
                return Response({"error": "Utilisateur existe déjà."}, status=400)
            else:
                logger.info(f"Suppression de l'utilisateur orphelin: {existing_user.username}")
                try:
                    existing_user.delete()
                    logger.info("Utilisateur orphelin supprimé avec succès")
                except Exception as delete_error:
                    logger.warning(f"Impossible de supprimer l'utilisateur orphelin: {delete_error}")
                    email = f"{email}_new_{int(datetime.now().timestamp())}"
                    logger.info(f"Nouveau email utilisé: {email}")

        with transaction.atomic():
            try:
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    nom=nom,
                    role='CONSULTANT'
                )
                logger.info(f"Utilisateur créé: {user.username} (ID: {user.id})")
            except Exception as user_error:
                logger.error(f"Erreur création utilisateur: {user_error}")
                return Response({
                    "success": False,
                    "error": f"Erreur lors de la création de l'utilisateur: {str(user_error)}"
                }, status=500)

            data = {
                'user': user.id,
                'prenom': prenom,
                'nom': nom,
                'email': email,
                'telephone': request.data.get('telephone', ''),
                'pays': request.data.get('pays', ''),
                'ville': request.data.get('ville', ''),
                'date_debut_dispo': request.data.get('date_debut_dispo'),
                'date_fin_dispo': request.data.get('date_fin_dispo'),
                'domaine_principal': domaine_principal,
                'specialite': request.data.get('specialite', ''),
                'expertise': 'Débutant',
                'statut': 'En_attente',
                'is_validated': False
            }

            if 'cv' in request.FILES:
                data['cv'] = request.FILES['cv']
            if 'photo' in request.FILES:
                data['photo'] = request.FILES['photo']

            try:
                serializer = ConsultantSerializer(data=data)
                if serializer.is_valid():
                    consultant = serializer.save()
                    logger.info(f"Consultant créé: {consultant.nom} {consultant.prenom} (ID: {consultant.id})")
                else:
                    logger.error(f"Erreur de validation: {serializer.errors}")
                    user.delete()
                    return Response({
                        "success": False,
                        "errors": serializer.errors
                    }, status=400)
            except Exception as consultant_error:
                logger.error(f"Erreur création consultant: {consultant_error}")
                user.delete()
                return Response({
                    "success": False,
                    "error": f"Erreur lors de la création du consultant: {str(consultant_error)}"
                }, status=500)

            competences_str = request.data.get('competences')
            if competences_str:
                try:
                    competences = [c.strip() for c in competences_str.split(',') if c.strip()]
                    for comp in competences:
                        if not Competence.objects.filter(consultant=consultant, nom_competence__iexact=comp).exists():
                            Competence.objects.create(
                                consultant=consultant,
                                nom_competence=comp,
                                niveau=2
                            )
                    logger.info(f"{len(competences)} compétences manuelles ajoutées")
                except Exception as comp_error:
                    logger.warning(f"Erreur ajout compétences: {comp_error}")

            try:
                email_sent = send_registration_email(consultant)
                if email_sent:
                    logger.info(f"Email de confirmation envoyé avec succès à {consultant.email}")
                else:
                    logger.warning(f"Échec de l'envoi d'email à {consultant.email}")
            except Exception as e:
                logger.error(f"Erreur lors de l'envoi de l'email de confirmation: {str(e)}")

            return Response({
                "success": True,
                "message": "Consultant créé avec succès. Votre compte est en attente de validation par un administrateur.",
                "consultant_id": consultant.id,
                "is_validated": False
            }, status=201)
    except Exception as e:
        logger.error(f"Erreur lors de l'inscription: {str(e)}")
        return Response({
            "success": False,
            "error": str(e)
        }, status=500)


@api_view(['POST'])
def consultant_login(request):
    """Connecte un consultant existant"""
    logger.info("Tentative de connexion consultant:", request.data)
    email = request.data.get('email')
    password = request.data.get('password')
    if not email or not password:
        logger.warning(f"Email ou mot de passe manquant")
        return Response({"error": "Email et mot de passe requis"}, status=400)
    try:
        user = User.objects.get(username=email)
        logger.info(f"Utilisateur trouvé: {user.username} (ID: {user.id})")
        if not user.check_password(password):
            logger.warning(f"Mot de passe incorrect pour {email}")
            return Response({"error": "Mot de passe incorrect"}, status=400)
        if not hasattr(user, 'consultant_profile'):
            logger.warning(f"L'utilisateur {email} n'est pas un consultant")
            consultants = Consultant.objects.filter(user=user)
            if consultants.exists():
                consultant = consultants.first()
                logger.info(f"Consultant trouvé manuellement: {consultant.nom} (ID: {consultant.id})")
                if not consultant.is_validated:
                    return Response({
                        "error": "Votre compte est en attente de validation par un administrateur",
                        "is_validated": False
                    }, status=403)
                return Response({
                    "consultant_id": consultant.id,
                    "is_validated": True
                })
            else:
                return Response({"error": "Ce compte n'est pas un consultant"}, status=400)
        consultant = user.consultant_profile
        if not consultant.is_validated:
            return Response({
                "error": "Votre compte est en attente de validation par un administrateur",
                "is_validated": False
            }, status=403)
        logger.info(f"Connexion réussie pour {email} - ID consultant: {consultant.id}")
        return Response({
            "consultant_id": consultant.id,
            "is_validated": True
        })
    except User.DoesNotExist:
        logger.warning(f"Utilisateur non trouvé: {email}")
        return Response({"error": "Email incorrect"}, status=404)
    except Exception as e:
        logger.error(f"Erreur inattendue lors de la connexion: {e}")
        try:
            consultant = Consultant.objects.filter(email=email).first()
            if consultant:
                logger.info(f"Consultant trouvé par email: {consultant.nom} (ID: {consultant.id})")
                if consultant.user and consultant.user.check_password(password):
                    if not consultant.is_validated:
                        return Response({
                            "error": "Votre compte est en attente de validation par un administrateur",
                            "is_validated": False
                        }, status=403)
                    return Response({
                        "consultant_id": consultant.id,
                        "is_validated": True
                    })
        except Exception:
            pass
        return Response({"error": "Erreur lors de la connexion"}, status=500)


# ==========================================
# ENDPOINTS DE TEST ET DE DÉBOGAGE
# ==========================================

@api_view(['POST'])
def test_password_reset_email(request):
    """Fonction de test pour vérifier l'envoi d'email (DEBUG uniquement)"""
    if not settings.DEBUG:
        return Response({"error": "Disponible uniquement en mode DEBUG"}, status=403)
    try:
        email = request.data.get('email', 'test@example.com')
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({"error": f"Utilisateur avec email {email} non trouvé"}, status=404)
        token = default_token_generator.make_token(user)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        reset_url = f"http://localhost:5173/reset-password/{uid}/{token}"
        token_valid = default_token_generator.check_token(user, token)
        result = send_password_reset_email(user, reset_url)
        return Response({
            "success": result,
            "message": f"Email de test {'envoyé' if result else 'échoué'} à {email}",
            "reset_url": reset_url,
            "uid": uid,
            "token_preview": token[:10] + "...",
            "token_valid": token_valid,
            "user_id": user.id,
        })
    except Exception as e:
        logger.error(f"Erreur test email: {str(e)}")
        return Response({"error": str(e)}, status=500)


@api_view(['GET'])
def debug_database_structure(request):
    """Fonction de débogage pour vérifier quels champs existent réellement dans la table"""
    try:
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("DESCRIBE consultants_consultant")
            fields_info = cursor.fetchall()
            existing_fields = []
            for field_info in fields_info:
                existing_fields.append({
                    'field': field_info[0],
                    'type': field_info[1],
                    'null': field_info[2],
                    'key': field_info[3],
                    'default': field_info[4],
                    'extra': field_info[5]
                })
        attempted_fields = [
            'startAvailability', 'endAvailability', 'firstName', 'lastName', 
            'phone', 'country', 'city', 'cvFilename', 'standardizedCvFilename',
            'profileImage', 'annees_experience', 'formation_niveau', 
            'certifications_count', 'projets_realises', 'leadership_experience',
            'international_experience', 'expertise_score'
        ]
        field_names = [field['field'] for field in existing_fields]
        missing_fields = [field for field in attempted_fields if field not in field_names]
        return Response({
            'existing_fields': existing_fields,
            'missing_fields': missing_fields,
            'attempted_fields': attempted_fields,
            'total_existing': len(existing_fields),
            'total_missing': len(missing_fields)
        })
    except Exception as e:
        return Response({'error': str(e)}, status=500)


# ==========================================
# ENDPOINTS DE DÉBOGAGE SUPPLÉMENTAIRES
# ==========================================

@api_view(['GET'])
def debug_consultant_missions(request, consultant_id):
    """
    Endpoint de débogage pour diagnostiquer les problèmes de missions
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)

        all_matches = MatchingResult.objects.filter(consultant=consultant)
        validated_matches = all_matches.filter(is_validated=True)
        
        try:
            from .models import Mission
            direct_missions = Mission.objects.filter(consultant=consultant)
        except ImportError:
            direct_missions = []

        debug_info = {
            "consultant_info": {
                "id": consultant.id,
                "nom": consultant.nom,
                "prenom": consultant.prenom,
                "email": consultant.email,
                "is_validated": consultant.is_validated,
                "statut": consultant.statut
            },
            "missions_directes": {
                "count": direct_missions.count() if direct_missions else 0,
                "missions": [
                    {
                        "id": mission.id,
                        "nom_projet": mission.nom_projet,
                        "appel_offre_id": mission.appel_offre.id,
                        "appel_offre_titre": getattr(mission.appel_offre, 'titre', 'N/A'),
                        "statut": mission.statut,
                        "created_at": mission.created_at.isoformat()
                    } for mission in direct_missions
                ] if direct_missions else []
            },
            "matchings": {
                "total_count": all_matches.count(),
                "validated_count": validated_matches.count(),
                "all_matchings": [
                    {
                        "id": match.id,
                        "appel_offre_id": match.appel_offre.id,
                        "appel_offre_titre": getattr(match.appel_offre, 'titre', 'N/A'),
                        "is_validated": match.is_validated,
                        "score": float(match.score),
                        "created_at": match.created_at.isoformat()
                    } for match in all_matches
                ]
            },
            "api_test": {
                "url_missions": f"/api/consultant/{consultant_id}/missions/",
                "expected_response": "JSON avec success: true et liste missions"
            }
        }

        logger.info(f"Debug consultant missions - Consultant ID: {consultant_id}")
        logger.info(f"Missions directes: {direct_missions.count() if direct_missions else 0}")
        logger.info(f"Matchings validés: {validated_matches.count()}")

        return Response(debug_info)
        
    except Exception as e:
        logger.error(f"Erreur dans debug_consultant_missions: {str(e)}")
        return Response({"error": str(e)}, status=500)


@api_view(['GET'])
def debug_matching_status(request, consultant_id=None, appel_offre_id=None):
    """
    Endpoint de débogage pour vérifier l'état des matchings
    Accessible uniquement en mode DEBUG
    """
    if not settings.DEBUG:
        return Response({"error": "Endpoint disponible uniquement en mode DEBUG"}, status=403)

    try:
        filters = {}
        if consultant_id:
            filters['consultant_id'] = consultant_id
        if appel_offre_id:
            filters['appel_offre_id'] = appel_offre_id

        matchings = MatchingResult.objects.filter(**filters)

        results = []
        for match in matchings:
            results.append({
                'id': match.id,
                'consultant_id': match.consultant.id,
                'consultant_nom': f"{match.consultant.prenom} {match.consultant.nom}",
                'appel_offre_id': match.appel_offre.id,
                'appel_offre_nom': match.appel_offre.titre,
                'score': float(match.score),
                'is_validated': match.is_validated,
                'created_at': match.created_at
            })

        return Response({
            'success': True,
            'count': len(results),
            'matchings': results
        })
    except Exception as e:
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['GET'])
def debug_skills_match(request, consultant_id, appel_offre_id):
    """
    Endpoint de débogage pour analyser le calcul du score des compétences
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        appel_offre = get_object_or_404(AppelOffre, id=appel_offre_id)
        
        consultant_skills = list(
            Competence.objects.filter(consultant=consultant).values_list('nom_competence', 'niveau')
        )
        
        description_lower = appel_offre.description.lower() if appel_offre.description else ""
        words = re.findall(r'\b(\w{4,})\b', description_lower)
        stop_words = {'dans', 'pour', 'avec', 'cette', 'votre', 'notre', 'leur', 'vous', 'nous', 'être', 'avoir'}
        keywords = [word for word in words if word not in stop_words and not word.isdigit()]
        
        domain_scores = {}
        domain_matches = {}
        for domain, skills_list in ALL_SKILLS.items():
            domain_scores[domain] = 0
            domain_matches[domain] = []
            
            for skill in skills_list:
                skill_lower = skill.lower()
                if skill_lower in description_lower:
                    domain_scores[domain] += 1
                    domain_matches[domain].append(skill)
        
        date_score = calculate_date_match_score_updated(consultant, appel_offre)
        skills_score = calculate_skills_match_score_updated(consultant, appel_offre)
        global_score = (date_score * 0.3) + (skills_score * 0.7)
        
        return Response({
            'consultant_skills': consultant_skills,
            'appel_offre_keywords': keywords,
            'domain_scores': domain_scores,
            'domain_matches': domain_matches,
            'date_score': date_score,
            'skills_score': skills_score,
            'global_score': global_score,
            'description_length': len(description_lower)
        })
    except Exception as e:
        logger.error(f"Erreur lors du débogage des compétences: {str(e)}")
        return Response({'error': str(e)}, status=500)

# ==========================================
# FONCTIONS CV RICHAT (10 fonctions)
# ==========================================

@api_view(['GET'])
def check_richat_cv_status(request, consultant_id):
    """
    Vérifie si un CV Richat existe pour un consultant
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        
        cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
        os.makedirs(cv_dir, exist_ok=True)
        
        found_files = []
        
        if os.path.exists(cv_dir):
            try:
                all_files = os.listdir(cv_dir)
                for filename in all_files:
                    if filename.endswith('.pdf'):
                        filename_lower = filename.lower()
                        consultant_match = False
                        
                        if f"_{consultant_id}_" in filename or f"standardized_cv_{consultant_id}" in filename:
                            consultant_match = True
                        elif consultant.nom and consultant.prenom:
                            name_variants = [
                                f"{consultant.prenom}_{consultant.nom}".lower(),
                                f"{consultant.nom}_{consultant.prenom}".lower(),
                                f"{consultant.prenom}{consultant.nom}".lower()
                            ]
                            if any(variant in filename_lower for variant in name_variants):
                                consultant_match = True
                        
                        if consultant_match:
                            file_path = os.path.join(cv_dir, filename)
                            if os.path.exists(file_path):
                                file_stats = os.stat(file_path)
                                found_files.append({
                                    'filename': filename,
                                    'file_size': file_stats.st_size,
                                    'created_at': datetime.fromtimestamp(file_stats.st_ctime).isoformat(),
                                    'file_path': file_path
                                })
            except Exception as list_error:
                logger.error(f"Erreur lors de la lecture du répertoire CV: {str(list_error)}")
        
        found_files.sort(key=lambda x: x['created_at'], reverse=True)
        
        if found_files:
            latest_cv = found_files[0]
            return Response({
                'available': True,
                'filename': latest_cv['filename'],
                'created_at': latest_cv['created_at'],
                'file_size': latest_cv['file_size'],
                'download_url': f"/api/consultant/{consultant_id}/download-cv/"
            })
        else:
            return Response({
                'available': False,
                'message': 'Aucun CV Richat trouvé pour ce consultant'
            })
            
    except Exception as e:
        logger.error(f"Erreur lors de la vérification du CV Richat pour consultant {consultant_id}: {str(e)}")
        return Response({
            'available': False,
            'error': str(e)
        }, status=500)


@api_view(['GET'])
def check_standardized_cv(request, consultant_id):
    """
    Vérifie si un CV standardisé existe pour un consultant
    """
    try:
        standardized_dir = os.path.join(settings.MEDIA_ROOT, "standardized_cvs")
        os.makedirs(standardized_dir, exist_ok=True)
        
        matching_files = []
        try:
            files = default_storage.listdir("standardized_cvs")[1]
            matching_files = [f for f in files if f.startswith(f"standardized_cv_{consultant_id}_")]
        except Exception as e:
            logger.error(f"Erreur lors de la lecture du répertoire: {str(e)}")
            matching_files = []
        
        if not matching_files:
            return Response({"available": False, "message": "Aucun CV standardisé trouvé"})
        
        matching_files.sort(reverse=True)
        latest_cv = matching_files[0]
        file_path = os.path.join(standardized_dir, latest_cv)
        
        if not os.path.exists(file_path):
            return Response({"available": False, "message": "Fichier CV standardisé introuvable"})
        
        return Response({
            "available": True,
            "filename": latest_cv,
            "created_at": datetime.fromtimestamp(os.path.getctime(file_path)).strftime('%Y-%m-%d %H:%M:%S')
        })
        
    except Exception as e:
        logger.error(f"Erreur lors de la vérification du CV standardisé: {str(e)}")
        return Response({"available": False, "error": str(e)}, status=500)


@api_view(['GET'])
def download_richat_cv(request, consultant_id):
    """
    Télécharge le CV Richat le plus récent d'un consultant
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
        
        if not os.path.exists(cv_dir):
            return Response({
                'success': False,
                'error': 'Répertoire CV introuvable'
            }, status=404)
        
        found_files = []
        try:
            all_files = os.listdir(cv_dir)
            for filename in all_files:
                if filename.endswith('.pdf'):
                    filename_lower = filename.lower()
                    consultant_match = False
                    
                    if f"_{consultant_id}_" in filename or f"standardized_cv_{consultant_id}" in filename:
                        consultant_match = True
                    elif consultant.nom and consultant.prenom:
                        name_variants = [
                            f"{consultant.prenom}_{consultant.nom}".lower(),
                            f"{consultant.nom}_{consultant.prenom}".lower()
                        ]
                        if any(variant in filename_lower for variant in name_variants):
                            consultant_match = True
                    
                    if consultant_match:
                        file_path = os.path.join(cv_dir, filename)
                        if os.path.exists(file_path):
                            file_stats = os.stat(file_path)
                            found_files.append({
                                'filename': filename,
                                'created_at': file_stats.st_ctime,
                                'file_path': file_path
                            })
        except Exception as e:
            logger.error(f"Erreur lors de la recherche de fichiers CV: {str(e)}")
            return Response({
                'success': False,
                'error': 'Erreur lors de la recherche des fichiers CV'
            }, status=500)
        
        if not found_files:
            return Response({
                'success': False,
                'error': 'Aucun CV Richat trouvé pour ce consultant'
            }, status=404)
        
        found_files.sort(key=lambda x: x['created_at'], reverse=True)
        latest_cv = found_files[0]
        
        if not os.path.exists(latest_cv['file_path']):
            return Response({
                'success': False,
                'error': 'Fichier CV introuvable sur le serveur'
            }, status=404)
        
        try:
            response = FileResponse(
                open(latest_cv['file_path'], 'rb'),
                content_type='application/pdf'
            )
            response['Content-Disposition'] = f'attachment; filename="CV_Richat_{consultant.prenom}_{consultant.nom}.pdf"'
            return response
        except Exception as e:
            logger.error(f"Erreur lors du téléchargement: {str(e)}")
            return Response({
                'success': False,
                'error': 'Erreur lors du téléchargement du fichier'
            }, status=500)
            
    except Exception as e:
        logger.error(f"Erreur générale lors du téléchargement du CV Richat: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['GET'])
def download_standardized_cv(request, consultant_id):
    """
    Télécharge le CV standardisé d'un consultant
    """
    try:
        standardized_dir = os.path.join(settings.MEDIA_ROOT, "standardized_cvs")
        os.makedirs(standardized_dir, exist_ok=True)
        
        pattern = f"standardized_cv_{consultant_id}_*.pdf"
        try:
            files = default_storage.listdir("standardized_cvs")[1]
        except Exception as e:
            logger.error(f"Erreur lors de la lecture du répertoire: {str(e)}")
            os.makedirs(os.path.join(settings.MEDIA_ROOT, "standardized_cvs"), exist_ok=True)
            files = []
        
        matching_files = [f for f in files if f.startswith(f"standardized_cv_{consultant_id}_")]
        
        if not matching_files:
            return Response({"error": "Aucun CV standardisé trouvé pour ce consultant"}, 
                          status=status.HTTP_404_NOT_FOUND)
        
        matching_files.sort(reverse=True)
        latest_cv = matching_files[0]
        file_path = os.path.join(standardized_dir, latest_cv)
        
        if not os.path.exists(file_path):
            logger.error(f"Fichier introuvable: {file_path}")
            return Response({"error": "Fichier CV standardisé introuvable sur le serveur"}, 
                          status=status.HTTP_404_NOT_FOUND)
        
        try:
            with open(file_path, 'rb') as f:
                file_data = f.read()
        except Exception as e:
            logger.error(f"Erreur lors de la lecture du fichier: {str(e)}")
            return Response({"error": f"Erreur lors de l'accès au fichier: {str(e)}"}, 
                          status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        response = FileResponse(open(file_path, 'rb'), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="CV_Standardisé_{consultant_id}.pdf"'
        return response
        
    except Exception as e:
        logger.error(f"Erreur lors du téléchargement du CV standardisé: {str(e)}")
        return Response({"error": f"Erreur lors du téléchargement du CV standardisé: {str(e)}"}, 
                      status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def download_specific_richat_cv(request, consultant_id, filename):
    """
    Télécharge un CV Richat spécifique par nom de fichier
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
        file_path = os.path.join(cv_dir, filename)

        if not os.path.exists(file_path):
            return Response({'success': False, 'error': 'Fichier CV introuvable.'}, status=404)

        identifiers = [
            str(consultant.id),
            consultant.nom.lower() if consultant.nom else '',
            consultant.prenom.lower() if consultant.prenom else ''
        ]
        filename_lower = filename.lower()
        if not any(identifier in filename_lower for identifier in identifiers if identifier):
            return Response({'success': False, 'error': 'Accès non autorisé à ce fichier.'}, status=403)

        response = FileResponse(open(file_path, 'rb'), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    except Exception as e:
        logger.error(f"Erreur lors du téléchargement: {str(e)}")
        return Response({'success': False, 'error': 'Erreur serveur.'}, status=500)


@api_view(['POST'])
@parser_classes([JSONParser])
def generate_richat_cv_complete(request, consultant_id):
    """
    Génère un CV complet au format Richat à partir des données saisies
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        cv_data_json = request.data
        
        if not cv_data_json:
            return Response({
                'success': False,
                'error': 'Aucune donnée CV fournie'
            }, status=400)
        
        # Créer un objet de données CV simplifié
        nom_expert = cv_data_json.get('nom_expert', '')
        if not nom_expert:
            return Response({
                'success': False,
                'error': 'Le nom de l\'expert est requis'
            }, status=400)
        
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY
        from io import BytesIO
        
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, 
                              topMargin=0.5*inch, bottomMargin=0.5*inch,
                              leftMargin=0.5*inch, rightMargin=0.5*inch)
        
        styles = getSampleStyleSheet()
        
        title_style = ParagraphStyle(
            'RichatTitle',
            parent=styles['Title'],
            fontSize=16,
            textColor=colors.HexColor('#1e40af'),
            spaceAfter=20,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        )
        
        header_style = ParagraphStyle(
            'RichatHeader',
            parent=styles['Heading1'],
            fontSize=14,
            textColor=colors.HexColor('#1e40af'),
            spaceAfter=12,
            spaceBefore=20,
            fontName='Helvetica-Bold'
        )
        
        body_style = ParagraphStyle(
            'RichatBody',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.black,
            spaceAfter=6,
            alignment=TA_JUSTIFY,
            fontName='Helvetica'
        )
        
        story = []
        
        story.append(Paragraph(f"{nom_expert} - {cv_data_json.get('titre_professionnel', 'Consultant')}", title_style))
        story.append(Spacer(1, 0.2*inch))
        story.append(Paragraph("CURRICULUM VITAE (CV)", header_style))
        story.append(Spacer(1, 0.1*inch))
        
        # Informations personnelles
        personal_data = [
            ['Titre', cv_data_json.get('titre', 'Mr.')],
            ['Nom de l\'expert', nom_expert],
            ['Date de naissance', cv_data_json.get('date_naissance', '')],
            ['Pays de citoyenneté/résidence', cv_data_json.get('pays_residence', '')]
        ]
        
        personal_table = Table(personal_data, colWidths=[2*inch, 4*inch])
        personal_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.white),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(personal_table)
        story.append(Spacer(1, 0.2*inch))
        
        # Titre professionnel
        story.append(Paragraph(cv_data_json.get('titre_professionnel', 'Consultant'), 
                              ParagraphStyle('ProfTitle', fontSize=14, alignment=TA_CENTER, 
                                           fontName='Helvetica-Bold', spaceAfter=15)))
        
        # Résumé
        story.append(Paragraph("Résumé du Profil", header_style))
        story.append(Paragraph(cv_data_json.get('resume_profil', ''), body_style))
        story.append(Spacer(1, 0.15*inch))
        
        # Formations
        formations = cv_data_json.get('formations', [])
        if formations:
            story.append(Paragraph("Éducation :", header_style))
            formation_data = [['Nom École/Université', 'Période d\'étude', 'Diplôme obtenu | Spécialisation']]
            for formation in formations:
                if formation.get('nom_ecole'):
                    formation_data.append([
                        formation.get('nom_ecole', ''),
                        formation.get('periode_etude', ''),
                        f"{formation.get('diplome_obtenu', '')} ({formation.get('specialisation', '')})"
                    ])
            if len(formation_data) > 1:
                formation_table = Table(formation_data, colWidths=[2.5*inch, 1.5*inch, 2.5*inch])
                formation_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f3f4f6')),
                    ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (2, 0), 'Helvetica-Bold'),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (-1, -1), 9),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ]))
                story.append(formation_table)
                story.append(Spacer(1, 0.15*inch))
        
        # Expériences
        experiences = cv_data_json.get('experiences', [])
        if experiences:
            story.append(Paragraph("Expérience professionnelle :", header_style))
            exp_data = [['Période', 'Nom de l\'employeur, Titre professionnel', 'Pays', 'Résumé des activités']]
            for exp in experiences:
                if exp.get('nom_employeur'):
                    exp_data.append([
                        exp.get('periode', ''),
                        f"{exp.get('nom_employeur', '')}\n{exp.get('titre_professionnel', '')}",
                        exp.get('pays', ''),
                        exp.get('activites', '')
                    ])
            if len(exp_data) > 1:
                exp_table = Table(exp_data, colWidths=[1*inch, 2*inch, 1*inch, 2.5*inch])
                exp_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f3f4f6')),
                    ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (-1, -1), 8),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ]))
                story.append(exp_table)
                story.append(Spacer(1, 0.15*inch))
        
        # Langues
        langues = cv_data_json.get('langues', [])
        if langues:
            story.append(Paragraph("Langues parlées :", header_style))
            langue_data = [['', 'Parler', 'Lecture', 'Éditorial']]
            for langue in langues:
                if langue.get('langue'):
                    langue_data.append([
                        langue.get('langue', ''),
                        langue.get('parler', ''),
                        langue.get('lecture', ''),
                        langue.get('editorial', '')
                    ])
            if len(langue_data) > 1:
                langue_table = Table(langue_data, colWidths=[1.5*inch, 1.5*inch, 1.5*inch, 1.5*inch])
                langue_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f3f4f6')),
                    ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (-1, -1), 10),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ]))
                story.append(langue_table)
                story.append(Spacer(1, 0.15*inch))
        
        # Missions de référence
        missions = cv_data_json.get('missions_reference', [])
        if missions:
            story.append(Paragraph("Adéquation à la mission :", header_style))
            for mission in missions:
                if mission.get('nom_projet'):
                    mission_data = [
                        ['Nom du projet :', mission.get('nom_projet', '')],
                        ['Date :', mission.get('date', '')],
                        ['Société :', mission.get('societe', '')],
                        ['Poste occupé :', mission.get('poste_occupe', '')],
                        ['Lieu :', mission.get('lieu', '')],
                        ['Client / Bailleur :', mission.get('client_bailleur', '')],
                        ['Brève description du projet :', mission.get('description_projet', '')],
                        ['Type ou secteur d\'activité :', mission.get('type_secteur', '')],
                        ['Activités et responsabilités :', mission.get('activites_responsabilites', '')]
                    ]
                    mission_table = Table(mission_data, colWidths=[2*inch, 4*inch])
                    mission_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
                        ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                        ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
                        ('FONTSIZE', (0, 0), (-1, -1), 9),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ]))
                    story.append(mission_table)
                    story.append(Spacer(1, 0.1*inch))
        
        # Certifications
        certifications = cv_data_json.get('certifications', [])
        if certifications:
            story.append(Paragraph("Certifications:", header_style))
            for cert in certifications:
                story.append(Paragraph(f"• {cert}", body_style))
            story.append(Spacer(1, 0.1*inch))
        
        doc.build(story)
        buffer.seek(0)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"CV_Richat_{nom_expert.replace(' ', '_')}_{timestamp}.pdf"
        
        cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
        os.makedirs(cv_dir, exist_ok=True)
        file_path = os.path.join(cv_dir, filename)
        
        with open(file_path, 'wb') as f:
            f.write(buffer.getvalue())
        
        file_url = f"{settings.MEDIA_URL}standardized_cvs/{filename}"
        
        return Response({
            'success': True,
            'message': 'CV Richat généré avec succès',
            'cv_url': file_url,
            'filename': filename,
            'file_size': len(buffer.getvalue()),
            'generated_at': datetime.now().isoformat(),
            'consultant_name': nom_expert,
            'format': 'richat_professional_standard'
        }, status=200)
        
    except Exception as e:
        logger.error(f"Erreur lors de la génération du CV Richat: {str(e)}")
        return Response({
            'success': False,
            'error': f'Erreur lors de la génération du CV: {str(e)}'
        }, status=500)


@api_view(['POST'])
@parser_classes([JSONParser])
def validate_richat_cv(request, consultant_id):
    """
    Valide les données du CV Richat avant génération
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        cv_data = request.data
        
        errors = []
        warnings = []
        score = 100
        
        if not cv_data.get('nom_expert'):
            errors.append('Nom de l\'expert manquant')
            score -= 20
        
        if not cv_data.get('titre_professionnel'):
            errors.append('Titre professionnel manquant')
            score -= 20
            
        if not cv_data.get('resume_profil') or len(cv_data.get('resume_profil', '')) < 50:
            warnings.append('Résumé du profil trop court')
            score -= 10
            
        formations = cv_data.get('formations', [])
        if not any(f.get('nom_ecole') for f in formations):
            warnings.append('Aucune formation renseignée')
            score -= 10
            
        experiences = cv_data.get('experiences', [])
        if not any(e.get('nom_employeur') for e in experiences):
            warnings.append('Aucune expérience renseignée')
            score -= 15
        
        validation_result = {
            'valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'score': max(0, score),
            'recommendations': []
        }
        
        if score < 70:
            validation_result['recommendations'].append('Compléter les informations manquantes')
        if len(experiences) < 2:
            validation_result['recommendations'].append('Ajouter plus d\'expériences professionnelles')
            
        return Response({
            'success': True,
            'validation': validation_result
        })
        
    except Exception as e:
        logger.error(f"Erreur validation CV: {str(e)}")
        return Response({
            'success': False,
            'error': str(e),
            'validation': {
                'valid': False,
                'errors': [f'Erreur système: {str(e)}'],
                'score': 0
            }
        }, status=500)


@api_view(['GET'])
def get_richat_cv_template(request, consultant_id):
    """
    Retourne un template pré-rempli pour le CV Richat
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        
        competences = Competence.objects.filter(consultant=consultant)
        skills_list = [comp.nom_competence for comp in competences]
        skills_string = ', '.join(skills_list) if skills_list else 'Non spécifiées'
        
        template_data = {
            'titre': 'Mr.' if consultant.nom else 'Mme.',
            'nom_expert': f"{consultant.prenom or ''} {consultant.nom or ''}".strip(),
            'date_naissance': '',
            'pays_residence': f"{consultant.pays or 'Mauritanie'} - {consultant.ville or 'Nouakchott'}",
            'titre_professionnel': consultant.specialite or "Consultant",
            'resume_profil': f"Expert en {consultant.domaine_principal or 'Digital'} avec spécialisation en {consultant.specialite or 'consulting'}. " +
                           f"Consultant expérimenté avec un niveau d'expertise {consultant.expertise or 'Intermédiaire'}. " +
                           f"Compétences principales: {skills_string}.",
            'formations': [{
                'nom_ecole': '',
                'periode_etude': '',
                'diplome_obtenu': '',
                'specialisation': consultant.domaine_principal or ''
            }],
            'experiences': [{
                'periode': '',
                'nom_employeur': '',
                'titre_professionnel': consultant.specialite or '',
                'pays': consultant.pays or 'Mauritanie',
                'activites': ''
            }],
            'langues': [
                {'langue': 'Français', 'parler': '', 'lecture': '', 'editorial': ''},
                {'langue': 'Anglais', 'parler': '', 'lecture': '', 'editorial': ''},
                {'langue': 'Arabe', 'parler': 'Native speaker', 'lecture': 'Native speaker', 'editorial': 'Native speaker'}
            ],
            'missions_reference': [{
                'nom_projet': '',
                'date': '',
                'societe': '',
                'poste_occupe': '',
                'lieu': consultant.pays or 'Mauritanie',
                'client_bailleur': '',
                'description_projet': '',
                'type_secteur': consultant.domaine_principal or '',
                'activites_responsabilites': ''
            }],
            'certifications': [],
            'adhesions_professionnelles': 'N/A'
        }
        
        return Response({
            'success': True,
            'template_data': template_data,
            'consultant_info': {
                'nom': consultant.nom,
                'prenom': consultant.prenom,
                'email': consultant.email,
                'domaine_principal': consultant.domaine_principal,
                'specialite': consultant.specialite
            }
        })
        
    except Exception as e:
        logger.error(f"Erreur lors de la récupération du template CV: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['GET'])
def list_richat_cvs(request, consultant_id):
    """
    Liste tous les CV Richat générés pour un consultant
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        
        cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
        
        if not os.path.exists(cv_dir):
            return Response({
                'success': True,
                'cvs': [],
                'total_count': 0
            })
        
        cv_files = []
        consultant_name_patterns = [
            f"CV_Richat_{consultant.prenom}_{consultant.nom}",
            f"CV_Richat_{consultant.nom}_{consultant.prenom}",
            f"standardized_cv_{consultant.id}",
            f"CV_Richat_{consultant.prenom or ''}{consultant.nom or ''}"
        ]
        
        for filename in os.listdir(cv_dir):
            if filename.endswith('.pdf'):
                matches_consultant = any(pattern.replace(' ', '_') in filename for pattern in consultant_name_patterns if pattern)
                
                if matches_consultant:
                    file_path = os.path.join(cv_dir, filename)
                    if os.path.exists(file_path):
                        file_stats = os.stat(file_path)
                        cv_files.append({
                            'filename': filename,
                            'file_size': file_stats.st_size,
                            'created_at': datetime.fromtimestamp(file_stats.st_ctime).isoformat(),
                            'modified_at': datetime.fromtimestamp(file_stats.st_mtime).isoformat(),
                            'download_url': f"{settings.MEDIA_URL}standardized_cvs/{filename}",
                            'file_type': 'richat_professional_cv'
                        })
        
        cv_files.sort(key=lambda x: x['created_at'], reverse=True)
        
        return Response({
            'success': True,
            'cvs': cv_files,
            'total_count': len(cv_files),
            'consultant_name': f"{consultant.prenom} {consultant.nom}"
        })
        
    except Exception as e:
        logger.error(f"Erreur lors de la liste des CV Richat: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
def process_cv(request):
    """
    Traite un fichier CV (upload et extraction)
    """
    try:
        cv_file = request.FILES.get('cv')
        if not cv_file:
            return Response({"error": "Aucun fichier fourni"}, status=400)

        consultant_id = request.data.get('consultant_id', 'temp')
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"standardized_cv_{consultant_id}_{timestamp}.pdf"
        
        # Sauvegarder le fichier
        cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
        os.makedirs(cv_dir, exist_ok=True)
        file_path = os.path.join(cv_dir, filename)
        
        with open(file_path, 'wb+') as destination:
            for chunk in cv_file.chunks():
                destination.write(chunk)
        
        # Extraction des compétences
        competences, primary_domain = extract_competences_from_cv(file_path)
        
        # Sauvegarder les compétences si consultant existe
        if consultant_id != 'temp':
            try:
                consultant = Consultant.objects.get(id=consultant_id)
                if primary_domain and primary_domain != consultant.domaine_principal:
                    consultant.domaine_principal = primary_domain
                    consultant.save(update_fields=['domaine_principal'])
                
                existing_skills = set(
                    Competence.objects.filter(consultant=consultant)
                    .values_list('nom_competence', flat=True)
                )
                
                for competence_name in competences:
                    competence_clean = competence_name.strip().title()
                    if competence_clean.lower() not in [skill.lower() for skill in existing_skills]:
                        Competence.objects.create(
                            consultant=consultant,
                            nom_competence=competence_clean,
                            niveau=2
                        )
                        existing_skills.add(competence_clean)
            except Consultant.DoesNotExist:
                pass
        
        url = f"{settings.MEDIA_URL}standardized_cvs/{filename}"
        
        return Response({
            "success": True,
            "cv_url": url,
            "filename": filename,
            "extracted_data": {
                'competences': competences,
                'primary_domain': primary_domain
            }
        })
    except Exception as e:
        logger.error(f"Erreur dans process_cv: {str(e)}")
        return Response({"error": str(e)}, status=500)


# ==========================================
# FONCTIONS GED (9 fonctions)
# ==========================================

@api_view(['GET', 'POST'])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def documents_list(request):
    """
    Liste tous les documents ou crée un nouveau document
    """
    if request.method == 'GET':
        try:
            document_type = request.query_params.get('document_type')
            category_id = request.query_params.get('category_id')
            search = request.query_params.get('search')
            folder_type = request.query_params.get('folder_type')
            appel_offre_id = request.query_params.get('appel_offre_id')

            documents = DocumentGED.objects.all()

            if document_type and document_type not in ['null', 'tous', '']:
                documents = documents.filter(document_type=document_type)
            if category_id and category_id not in ['null', 'tous', '']:
                documents = documents.filter(category_id=category_id)
            if folder_type and folder_type not in ['null', 'tous', '']:
                documents = documents.filter(folder_type=folder_type)
            if appel_offre_id and appel_offre_id not in ['null', 'tous', '']:
                documents = documents.filter(appel_offre_id=appel_offre_id)
            if search:
                documents = documents.filter(
                    Q(title__icontains=search) |
                    Q(description__icontains=search) |
                    Q(tags__icontains=search)
                )

            documents = documents.order_by('-modified_date')
            serializer = DocumentGEDSerializer(documents, many=True)
            return Response(serializer.data)

        except Exception as e:
            logger.error(f"Erreur lors de la récupération des documents: {str(e)}")
            return Response({
                'error': 'Erreur lors de la récupération des documents',
                'detail': str(e)
            }, status=500)

    elif request.method == 'POST':
        try:
            serializer = DocumentGEDSerializer(data=request.data)
            if serializer.is_valid():
                if request.user.is_authenticated:
                    document = serializer.save(created_by=request.user)
                else:
                    document = serializer.save(created_by=None)

                if request.user.is_authenticated:
                    DocumentAccess.objects.create(
                        document=document,
                        user=request.user,
                        action='EDIT'
                    )

                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Erreur lors de la création du document: {str(e)}")
            return Response({
                'error': 'Erreur lors de la création du document',
                'detail': str(e)
            }, status=500)


@api_view(['GET', 'PUT', 'DELETE'])
@parser_classes([MultiPartParser, FormParser])
def document_detail(request, pk):
    """
    Récupère, modifie ou supprime un document spécifique
    """
    try:
        document = get_object_or_404(DocumentGED, pk=pk)
    except Exception as e:
        return Response({
            'error': 'Document non trouvé',
            'detail': str(e)
        }, status=404)

    if request.method == 'GET':
        try:
            if request.user.is_authenticated:
                DocumentAccess.objects.create(
                    document=document,
                    user=request.user,
                    action='VIEW'
                )
            serializer = DocumentGEDSerializer(document)
            return Response(serializer.data)
        except Exception as e:
            logger.error(f"Erreur lors de la récupération du document {pk}: {str(e)}")
            return Response({
                'error': 'Erreur lors de la récupération du document',
                'detail': str(e)
            }, status=500)

    elif request.method == 'PUT':
        try:
            serializer = DocumentGEDSerializer(document, data=request.data, partial=True)
            if serializer.is_valid():
                updated_doc = serializer.save()

                if 'file' in request.FILES:
                    from datetime import datetime
                    version_number = f"{datetime.now().strftime('%Y%m%d')}-{document.versions.count() + 1}"

                    if request.user.is_authenticated:
                        DocumentVersion.objects.create(
                            document=document,
                            version_number=version_number,
                            file=document.file,
                            comments=f"Version créée lors de la mise à jour du {datetime.now().strftime('%d/%m/%Y')}",
                            created_by=request.user
                        )
                    else:
                        DocumentVersion.objects.create(
                            document=document,
                            version_number=version_number,
                            file=document.file,
                            comments=f"Version créée lors de la mise à jour du {datetime.now().strftime('%d/%m/%Y')}",
                            created_by=None
                        )

                if request.user.is_authenticated:
                    DocumentAccess.objects.create(
                        document=document,
                        user=request.user,
                        action='EDIT'
                    )

                return Response(serializer.data)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Erreur lors de la mise à jour du document {pk}: {str(e)}")
            return Response({
                'error': 'Erreur lors de la mise à jour du document',
                'detail': str(e)
            }, status=500)

    elif request.method == 'DELETE':
        try:
            if request.user.is_authenticated:
                DocumentAccess.objects.create(
                    document=document,
                    user=request.user,
                    action='DELETE'
                )

            if document.file and document.file.name:
                try:
                    file_path = document.file.path
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        logger.info(f"Fichier supprimé: {file_path}")
                except Exception as file_error:
                    logger.warning(f"Erreur lors de la suppression du fichier physique: {str(file_error)}")

            document.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except Exception as e:
            logger.error(f"Erreur lors de la suppression du document {pk}: {str(e)}")
            return Response({
                'error': 'Erreur lors de la suppression du document',
                'detail': str(e)
            }, status=500)


@api_view(['GET'])
def document_download(request, pk):
    """
    Télécharge un document
    """
    try:
        document = get_object_or_404(DocumentGED, pk=pk)

        if not document.file or not document.file.name:
            return Response({
                'error': 'Aucun fichier associé à ce document'
            }, status=404)

        try:
            file_path = document.file.path
            if not os.path.exists(file_path):
                document.file_exists = False
                document.last_file_check = datetime.now()
                document.save(update_fields=['file_exists', 'last_file_check'])
                return Response({
                    'error': 'Le fichier physique est manquant sur le serveur',
                    'file_path': file_path
                }, status=404)
        except Exception as path_error:
            logger.error(f"Erreur lors de l'accès au chemin du fichier: {str(path_error)}")
            return Response({
                'error': 'Erreur lors de l\'accès au fichier',
                'detail': str(path_error)
            }, status=500)

        if request.user.is_authenticated:
            DocumentAccess.objects.create(
                document=document,
                user=request.user,
                action='DOWNLOAD'
            )

        file_name = os.path.basename(file_path)
        content_type, encoding = mimetypes.guess_type(file_path)
        content_type = content_type or 'application/octet-stream'

        try:
            response = FileResponse(open(file_path, 'rb'), content_type=content_type)
            response['Content-Disposition'] = f'attachment; filename="{file_name}"'
            document.file_exists = True
            document.save(update_fields=['file_exists'])
            return response
        except Exception as download_error:
            logger.error(f"Erreur lors du téléchargement: {str(download_error)}")
            return Response({
                'error': 'Erreur lors du téléchargement du fichier',
                'detail': str(download_error)
            }, status=500)

    except Exception as e:
        logger.error(f"Erreur générale lors du téléchargement du document {pk}: {str(e)}")
        return Response({
            'error': 'Erreur lors du téléchargement',
            'detail': str(e)
        }, status=500)


@api_view(['GET'])
def documents_by_appel_offre(request, appel_offre_id):
    """
    Récupère les documents liés à un appel d'offre
    """
    try:
        appel_offre = get_object_or_404(AppelOffre, id=appel_offre_id)
        documents = DocumentGED.objects.filter(appel_offre=appel_offre)

        result = {}
        ao_folder_types = [
            ('AO_ADMIN', 'Dossier administratif'),
            ('AO_TECHNIQUE', 'Dossier technique'),
            ('AO_FINANCE', 'Dossier financier'),
        ]
        ami_folder_types = [
            ('AMI_CONTEXTE', 'Contexte'),
            ('AMI_OUTREACH', 'Outreach'),
        ]
        general_folder_types = [
            ('GENERAL', 'Général'),
        ]
        all_folder_types = ao_folder_types + ami_folder_types + general_folder_types
        
        for folder_type, folder_label in all_folder_types:
            docs = documents.filter(folder_type=folder_type)
            if docs.exists():
                result[folder_type] = {
                    'label': folder_label,
                    'documents': DocumentGEDSerializer(docs, many=True).data
                }

        return Response({
            'appel_offre': {
                'id': appel_offre.id,
                'nom': appel_offre.titre,
                'client': appel_offre.client
            },
            'documents_by_folder': result
        })
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des documents par appel d'offre: {str(e)}")
        return Response({
            'error': 'Erreur lors de la récupération des documents',
            'detail': str(e)
        }, status=500)


@api_view(['GET'])
def document_versions(request, document_id):
    """
    Récupère les versions d'un document
    """
    try:
        document = get_object_or_404(DocumentGED, pk=document_id)
        versions = document.versions.all().order_by('-created_at')

        data = []
        for version in versions:
            data.append({
                'id': version.id,
                'version_number': version.version_number,
                'created_by': version.created_by.username if version.created_by else "Inconnu",
                'created_at': version.created_at,
                'comments': version.comments,
                'file_url': request.build_absolute_uri(version.file.url) if version.file else None
            })

        return Response(data)
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des versions: {str(e)}")
        return Response({
            'error': 'Erreur lors de la récupération des versions',
            'detail': str(e)
        }, status=500)


@api_view(['GET', 'POST'])
def document_categories(request):
    """
    Liste ou crée des catégories de documents
    """
    try:
        if request.method == 'GET':
            categories = DocumentCategory.objects.all().order_by('name')
            serializer = DocumentCategorySerializer(categories, many=True)
            return Response(serializer.data)

        elif request.method == 'POST':
            serializer = DocumentCategorySerializer(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error(f"Erreur dans document_categories: {str(e)}")
        return Response({
            'error': 'Erreur lors de la gestion des catégories',
            'detail': str(e)
        }, status=500)


@api_view(['PUT', 'DELETE'])
def document_category_detail(request, pk):
    """
    Modifie ou supprime une catégorie
    """
    try:
        category = get_object_or_404(DocumentCategory, pk=pk)

        if request.method == 'PUT':
            serializer = DocumentCategorySerializer(category, data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        elif request.method == 'DELETE':
            category.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
    except Exception as e:
        logger.error(f"Erreur dans document_category_detail: {str(e)}")
        return Response({
            'error': 'Erreur lors de la gestion de la catégorie',
            'detail': str(e)
        }, status=500)


@api_view(['GET'])
def document_stats(request):
    """
    Statistiques sur les documents dans la GED
    """
    try:
        total_documents = DocumentGED.objects.count()
        documents_by_type = {}

        for doc_type, label in DocumentGED.DOCUMENT_TYPES:
            count = DocumentGED.objects.filter(document_type=doc_type).count()
            documents_by_type[doc_type] = {
                'label': label,
                'count': count
            }

        recent_documents = DocumentGED.objects.order_by('-upload_date')[:5]
        recent_docs_data = DocumentGEDSerializer(recent_documents, many=True).data

        return Response({
            'total_documents': total_documents,
            'documents_by_type': documents_by_type,
            'recent_documents': recent_docs_data
        })
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des statistiques: {str(e)}")
        return Response({
            'error': 'Erreur lors de la récupération des statistiques',
            'detail': str(e)
        }, status=500)


@api_view(['POST'])
def cleanup_missing_files(request):
    """
    Nettoie les documents avec des fichiers manquants
    """
    try:
        if not request.user.is_authenticated or not request.user.is_staff:
            return Response({
                'error': 'Permission refusée'
            }, status=403)

        missing_files = []
        fixed_documents = []
        
        documents = DocumentGED.objects.all()
        
        for doc in documents:
            try:
                if doc.file and doc.file.name:
                    file_path = doc.file.path
                    if not os.path.exists(file_path):
                        missing_files.append({
                            'id': doc.id,
                            'title': doc.title,
                            'file_path': file_path
                        })
                        doc.file_exists = False
                        doc.last_file_check = datetime.now()
                        doc.save(update_fields=['file_exists', 'last_file_check'])
                        fixed_documents.append(doc.id)
                    else:
                        if not doc.file_exists:
                            doc.file_exists = True
                            doc.save(update_fields=['file_exists'])
                            fixed_documents.append(doc.id)
            except Exception as e:
                logger.error(f"Erreur lors de la vérification du document {doc.id}: {str(e)}")

        return Response({
            'success': True,
            'missing_files_count': len(missing_files),
            'missing_files': missing_files,
            'fixed_documents': fixed_documents
        })
    except Exception as e:
        logger.error(f"Erreur lors du nettoyage: {str(e)}")
        return Response({
            'error': 'Erreur lors du nettoyage',
            'detail': str(e)
        }, status=500)


# ==========================================
# FONCTION CLEANUP ORPHANED DATA
# ==========================================

@api_view(['POST'])
def cleanup_orphaned_data(request):
    """
    Nettoie les données orphelines après suppressions
    """
    try:
        if not request.user.is_authenticated or not request.user.is_staff:
            return Response({
                'error': 'Permission refusée'
            }, status=403)

        cleanup_results = {
            'orphaned_users': 0,
            'orphaned_files': 0,
            'orphaned_matchings': 0,
            'errors': []
        }

        # 1. Nettoyer les utilisateurs orphelins
        try:
            consultant_user_ids = set(Consultant.objects.values_list('user_id', flat=True))
            orphaned_users = User.objects.filter(
                role='CONSULTANT'
            ).exclude(id__in=consultant_user_ids)
            
            cleanup_results['orphaned_users'] = orphaned_users.count()
            orphaned_users.delete()
        except Exception as e:
            cleanup_results['errors'].append(f"Erreur nettoyage utilisateurs: {str(e)}")

        # 2. Nettoyer les matchings orphelins
        try:
            existing_consultant_ids = set(Consultant.objects.values_list('id', flat=True))
            orphaned_matchings = MatchingResult.objects.exclude(
                consultant_id__in=existing_consultant_ids
            )
            cleanup_results['orphaned_matchings'] = orphaned_matchings.count()
            orphaned_matchings.delete()
        except Exception as e:
            cleanup_results['errors'].append(f"Erreur nettoyage matchings: {str(e)}")

        # 3. Nettoyer les fichiers orphelins
        try:
            cv_dir = os.path.join(settings.MEDIA_ROOT, 'standardized_cvs')
            if os.path.exists(cv_dir):
                existing_consultant_ids = list(Consultant.objects.values_list('id', flat=True))
                for filename in os.listdir(cv_dir):
                    if filename.endswith('.pdf'):
                        match = re.search(r'standardized_cv_(\d+)_', filename)
                        if match:
                            consultant_id = int(match.group(1))
                            if consultant_id not in existing_consultant_ids:
                                try:
                                    file_path = os.path.join(cv_dir, filename)
                                    os.remove(file_path)
                                    cleanup_results['orphaned_files'] += 1
                                except Exception as e:
                                    cleanup_results['errors'].append(f"Erreur suppression {filename}: {str(e)}")
        except Exception as e:
            cleanup_results['errors'].append(f"Erreur nettoyage fichiers: {str(e)}")

        return Response({
            'success': True,
            'message': 'Nettoyage terminé',
            'results': cleanup_results
        })

    except Exception as e:
        logger.error(f"Erreur lors du nettoyage: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


# ==========================================
# FONCTIONS D'EXTRACTION DE COMPÉTENCES (utilitaires)
# ==========================================

def extract_competences_from_cv(file_path):
    """Extrait les compétences d'un fichier CV"""
    try:
        if not os.path.exists(file_path):
            return [], 'DIGITAL'
        
        file_ext = os.path.splitext(file_path)[1].lower()
        text = ""
        
        if file_ext == '.pdf':
            try:
                import fitz
                doc = fitz.open(file_path)
                for page_num in range(len(doc)):
                    page = doc[page_num]
                    text += page.get_text("text") + "\n"
                doc.close()
            except Exception as e:
                logger.error(f"Erreur extraction PDF: {e}")
                return [], 'DIGITAL'
        elif file_ext in ['.doc', '.docx']:
            try:
                if file_ext == '.docx':
                    import docx
                    doc = docx.Document(file_path)
                    text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
                else:
                    try:
                        import docx2txt
                        text = docx2txt.process(file_path)
                    except ImportError:
                        return [], 'DIGITAL'
            except Exception as e:
                logger.error(f"Erreur extraction Word: {e}")
                return [], 'DIGITAL'
        else:
            return [], 'DIGITAL'
        
        if not text or len(text.strip()) < 20:
            return [], 'DIGITAL'
        
        return extract_competences(text)
        
    except Exception as e:
        logger.error(f"Erreur générale d'extraction: {str(e)}")
        return [], 'DIGITAL'


def extract_competences(text, domain_principale=None):
    """Extrait les compétences du texte"""
    if not text or len(text.strip()) < 10:
        return [], 'DIGITAL'
    
    text_clean = text.lower().strip()
    competences_trouvees = set()
    domain_scores = {}
    
    for domain, skills_list in ALL_SKILLS.items():
        domain_score = 0
        domain_competences = []
        
        for skill in skills_list:
            skill_lower = skill.lower().strip()
            if skill_lower in text_clean:
                competences_trouvees.add(skill)
                domain_competences.append(skill)
                domain_score += 1
        
        domain_scores[domain] = {
            'score': domain_score,
            'competences': domain_competences,
            'pourcentage': (domain_score / len(skills_list)) * 100 if skills_list else 0
        }
    
    if domain_scores:
        domain_principal = max(domain_scores.items(), key=lambda x: x[1]['score'])[0]
        best_score = domain_scores[domain_principal]['score']
        if best_score == 0:
            domain_principal = domain_principale or 'DIGITAL'
    else:
        domain_principal = domain_principale or 'DIGITAL'
    
    return list(competences_trouvees), domain_principal
# ==========================================
# EXTRACTION DES COMPÉTENCES D'UN CONSULTANT
# ==========================================

@api_view(['POST'])
def extract_consultant_competences(request, consultant_id):
    """
    Extrait automatiquement les compétences du CV d'un consultant
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        
        logger.info(f"=== DÉBUT EXTRACTION COMPÉTENCES ===")
        logger.info(f"Consultant ID: {consultant_id}")
        logger.info(f"Consultant: {consultant.nom} {consultant.prenom}")
        
        # Vérifier que le consultant a un CV
        if not consultant.cv or not consultant.cv.name:
            logger.error("Aucun CV trouvé")
            return Response({
                'success': False,
                'error': 'Aucun CV trouvé pour ce consultant. Veuillez d\'abord télécharger votre CV.',
                'skills': []
            }, status=400)
        
        # Chemin du fichier CV
        cv_path = consultant.cv.path
        
        if not os.path.exists(cv_path):
            logger.error(f"Fichier introuvable: {cv_path}")
            return Response({
                'success': False,
                'error': 'Fichier CV introuvable sur le serveur. Veuillez télécharger à nouveau votre CV.',
                'skills': []
            }, status=404)
        
        logger.info(f"Fichier CV trouvé: {cv_path}")
        
        # Utiliser la fonction d'extraction
        competences, primary_domain = extract_competences_from_cv(cv_path)
        
        logger.info(f"Extraction terminée: {len(competences)} compétences trouvées")
        
        if not competences:
            # Essayer une extraction plus permissive
            logger.info("Première extraction vide, tentative avec méthode alternative...")
            
            try:
                with open(cv_path, 'rb') as f:
                    content = f.read()
                
                text_content = str(content, errors='ignore').lower()
                
                competences_alternatives = []
                for domain, skills_list in ALL_SKILLS.items():
                    for skill in skills_list:
                        skill_lower = skill.lower()
                        if skill_lower in text_content:
                            competences_alternatives.append(skill)
                
                competences_alternatives = list(set(competences_alternatives))
                
                if competences_alternatives:
                    competences = competences_alternatives
                    logger.info(f"Extraction alternative réussie: {len(competences)} compétences")
                else:
                    logger.warning("Aucune compétence détectée même avec méthode alternative")
                    return Response({
                        'success': False,
                        'error': 'Aucune compétence détectée dans votre CV.',
                        'skills': [],
                        'debug_info': {
                            'file_size': len(content),
                            'file_type': cv_path.split('.')[-1],
                            'content_preview': text_content[:200] + "..." if len(text_content) > 200 else text_content
                        }
                    }, status=200)
            except Exception as fallback_error:
                logger.error(f"Erreur dans l'extraction alternative: {fallback_error}")
                return Response({
                    'success': False,
                    'error': 'Erreur lors de l\'analyse du CV.',
                    'skills': []
                }, status=500)
        
        # Mettre à jour le domaine principal si détecté
        if primary_domain and primary_domain != consultant.domaine_principal:
            consultant.domaine_principal = primary_domain
            consultant.save(update_fields=['domaine_principal'])
            logger.info(f"Domaine principal mis à jour : {primary_domain}")
        
        # Sauvegarder les nouvelles compétences
        added_skills = []
        existing_skills = set(
            Competence.objects.filter(consultant=consultant)
            .values_list('nom_competence', flat=True)
        )
        
        logger.info(f"Compétences existantes: {len(existing_skills)}")
        
        for competence_name in competences:
            competence_clean = competence_name.strip().title()
            
            if competence_clean.lower() not in [skill.lower() for skill in existing_skills]:
                try:
                    Competence.objects.create(
                        consultant=consultant,
                        nom_competence=competence_clean,
                        niveau=2
                    )
                    added_skills.append(competence_clean)
                    existing_skills.add(competence_clean)
                    logger.debug(f"Compétence ajoutée: {competence_clean}")
                except Exception as comp_error:
                    logger.error(f"Erreur lors de l'ajout de la compétence {competence_clean}: {comp_error}")
        
        # Mettre à jour le niveau d'expertise du consultant
        total_competences = Competence.objects.filter(consultant=consultant).count()
        
        if total_competences >= 15:
            consultant.expertise = "Expert"
        elif total_competences >= 8:
            consultant.expertise = "Intermédiaire"
        elif total_competences >= 3:
            consultant.expertise = "Junior"
        else:
            consultant.expertise = "Débutant"
        
        consultant.save(update_fields=['expertise'])
        
        # Mettre à jour le champ skills pour l'affichage
        all_skills = list(existing_skills)
        if hasattr(consultant, 'skills'):
            consultant.skills = ', '.join(all_skills)
            consultant.save(update_fields=['skills'])
        
        logger.info(f"✓ Extraction terminée avec succès")
        logger.info(f"✓ {len(added_skills)} nouvelles compétences ajoutées")
        logger.info(f"✓ Total compétences: {len(all_skills)}")
        logger.info(f"✓ Niveau expertise: {consultant.expertise}")
        
        message = f"{len(added_skills)} nouvelles compétences extraites avec succès" if added_skills else "Aucune nouvelle compétence trouvée (toutes déjà présentes)"
        
        return Response({
            'success': True,
            'message': message,
            'skills': all_skills,
            'new_skills': added_skills,
            'total_skills': len(all_skills),
            'primary_domain': primary_domain,
            'expertise_level': consultant.expertise,
            'extraction_details': {
                'extracted_count': len(competences),
                'new_count': len(added_skills),
                'existing_count': len(existing_skills) - len(added_skills),
                'domain_detected': primary_domain
            }
        })
        
    except Exception as e:
        logger.error(f"❌ Erreur lors de l'extraction des compétences : {str(e)}")
        return Response({
            'success': False,
            'error': f'Erreur lors de l\'extraction : {str(e)}',
            'skills': []
        }, status=500)

# ==========================================
# ANALYSE D'EXPERTISE D'UN CONSULTANT
# ==========================================

@api_view(['GET'])
def get_consultant_expertise_analysis(request, consultant_id):
    """
    Analyse détaillée de l'expertise d'un consultant
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        
        logger.info(f"Analyse expertise pour consultant {consultant_id}: {consultant.nom} {consultant.prenom}")
        
        # Compter les compétences
        competences_count = Competence.objects.filter(consultant=consultant).count()
        
        # Déterminer le niveau d'expertise
        if competences_count >= 15:
            niveau_calcule = "Expert"
            score_total = min(100, 60 + (competences_count - 15) * 2)
        elif competences_count >= 8:
            niveau_calcule = "Intermédiaire"
            score_total = 40 + (competences_count - 8) * 4
        elif competences_count >= 3:
            niveau_calcule = "Junior"
            score_total = 20 + (competences_count - 3) * 6
        else:
            niveau_calcule = "Débutant"
            score_total = competences_count * 5
        
        score_total = min(100, max(0, score_total))
        
        # Compétences par domaine
        competences_by_domain = {}
        for domain in ALL_SKILLS.keys():
            domain_skills = Competence.objects.filter(
                consultant=consultant,
                nom_competence__in=ALL_SKILLS[domain]
            )
            competences_by_domain[domain] = domain_skills.count()
        
        # Progression vers le prochain niveau
        next_level = None
        if niveau_calcule == 'Débutant':
            next_level = {'level': 'Junior', 'needed': max(0, 3 - competences_count)}
        elif niveau_calcule == 'Junior':
            next_level = {'level': 'Intermédiaire', 'needed': max(0, 8 - competences_count)}
        elif niveau_calcule == 'Intermédiaire':
            next_level = {'level': 'Expert', 'needed': max(0, 15 - competences_count)}
        else:
            next_level = {'level': 'Max', 'needed': 0}
        
        return Response({
            'success': True,
            'consultant': {
                'id': consultant.id,
                'nom': f"{consultant.prenom} {consultant.nom}",
                'expertise_actuelle': consultant.expertise or niveau_calcule,
                'expertise_score': consultant.expertise_score or score_total,
                'competences_count': competences_count,
                'competences_by_domain': competences_by_domain,
                'progression': {
                    'next_level': next_level['level'],
                    'competences_needed': max(0, next_level['needed'])
                },
                'total_competences_possible': len(ALL_SKILLS.get(consultant.domaine_principal or 'DIGITAL', []))
            }
        })
        
    except Exception as e:
        logger.error(f"Erreur analyse expertise pour consultant {consultant_id}: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)


@api_view(['POST'])
def update_consultant_expertise_info(request, consultant_id):
    """
    Met à jour les informations d'expertise d'un consultant
    """
    try:
        consultant = get_object_or_404(Consultant, id=consultant_id)
        
        logger.info(f"Mise à jour expertise pour consultant {consultant_id}: {consultant.nom} {consultant.prenom}")
        logger.info(f"Données reçues: {request.data}")
        
        data = request.data
        updated_fields = []
        
        # Mise à jour des champs d'expertise
        if 'annees_experience' in data:
            consultant.annees_experience = int(data['annees_experience'])
            updated_fields.append('annees_experience')
            logger.info(f"Années d'expérience: {consultant.annees_experience}")
        
        if 'formation_niveau' in data:
            consultant.formation_niveau = data['formation_niveau']
            updated_fields.append('formation_niveau')
            logger.info(f"Niveau de formation: {consultant.formation_niveau}")
        
        if 'certifications_count' in data:
            consultant.certifications_count = int(data['certifications_count'])
            updated_fields.append('certifications_count')
            logger.info(f"Nombre de certifications: {consultant.certifications_count}")
        
        if 'projets_realises' in data:
            consultant.projets_realises = int(data['projets_realises'])
            updated_fields.append('projets_realises')
            logger.info(f"Projets réalisés: {consultant.projets_realises}")
        
        if 'leadership_experience' in data:
            consultant.leadership_experience = data['leadership_experience'] in [True, 'true', 'True']
            updated_fields.append('leadership_experience')
            logger.info(f"Expérience leadership: {consultant.leadership_experience}")
        
        if 'international_experience' in data:
            consultant.international_experience = data['international_experience'] in [True, 'true', 'True']
            updated_fields.append('international_experience')
            logger.info(f"Expérience internationale: {consultant.international_experience}")
        
        # Sauvegarder les modifications
        if updated_fields:
            consultant.save(update_fields=updated_fields)
            logger.info(f"Champs mis à jour: {updated_fields}")
        
        # Recalculer automatiquement l'expertise
        competences_count = Competence.objects.filter(consultant=consultant).count()
        
        if competences_count >= 15:
            consultant.expertise = "Expert"
        elif competences_count >= 8:
            consultant.expertise = "Intermédiaire"
        elif competences_count >= 4:
            consultant.expertise = "Junior"
        else:
            consultant.expertise = "Débutant"
        consultant.save(update_fields=['expertise'])
        
        logger.info(f"Nouveau niveau d'expertise: {consultant.expertise}")
        
        return Response({
            'success': True,
            'message': 'Niveau d\'expertise mis à jour avec succès',
            'consultant': {
                'id': consultant.id,
                'nom': f"{consultant.prenom} {consultant.nom}",
                'expertise_level': consultant.expertise,
                'expertise_score': consultant.expertise_score,
                'updated_fields': updated_fields
            }
        })
        
    except Exception as e:
        logger.error(f"Erreur mise à jour expertise pour consultant {consultant_id}: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)
        
@api_view(['POST'])
def run_scraping(request):
    """
    Exécute la commande de scraping avec les paramètres fournis
    """
    try:
        import sys
        
        data = request.data
        keywords = data.get('keywords', '')
        exclude_keywords = data.get('exclude_keywords', '')
        site = data.get('site', 'all')
        
        if keywords is None:
            keywords = ''
        if exclude_keywords is None:
            exclude_keywords = ''
        
        logger.info(f"Lancement du scraping - Site: {site}, Keywords: {keywords}, Exclude: {exclude_keywords}")
        
        python_path = sys.executable
        cmd = [python_path, 'manage.py', 'scraping', '--site', site]
        
        if keywords and keywords.strip():
            cmd.extend(['--keywords', keywords])
        
        if exclude_keywords and exclude_keywords.strip():
            cmd.extend(['--exclude-keywords', exclude_keywords])
        
        logger.info(f"Commande: {' '.join(cmd)}")
        logger.info(f"Python utilisé: {python_path}")
        
        # ✅ CORRECTION : text=False et décodage manuel
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=False,  # ← Désactiver le décodage automatique
            cwd=Path.cwd()
        )
        
        # ✅ Décoder manuellement
        stdout_str = result.stdout.decode('utf-8', errors='replace') if result.stdout else ''
        stderr_str = result.stderr.decode('utf-8', errors='replace') if result.stderr else ''
        
        logger.info(f"STDOUT: {stdout_str[:500] if stdout_str else 'Vide'}")
        logger.info(f"STDERR: {stderr_str[:500] if stderr_str else 'Vide'}")
        logger.info(f"RETURN CODE: {result.returncode}")
        
        offers_count = 0
        if stdout_str:
            for line in stdout_str.split('\n'):
                if '✅ Offre' in line:
                    offers_count += 1
        
        if result.returncode == 0:
            logger.info(f"Scraping terminé avec succès: {offers_count} offres")
            return Response({
                'success': True,
                'message': f'Scraping terminé avec succès',
                'offers_count': offers_count,
                'output': stdout_str[-1000:] if stdout_str else '',
                'return_code': result.returncode
            })
        else:
            error_msg = stderr_str or 'Erreur lors du scraping'
            logger.error(f"Erreur lors du scraping: {error_msg}")
            return Response({
                'success': False,
                'error': error_msg,
                'offers_count': offers_count,
                'output': stdout_str[-1000:] if stdout_str else '',
                'return_code': result.returncode
            }, status=500)
        
    except Exception as e:
        logger.error(f"Erreur dans run_scraping: {str(e)}")
        return Response({
            'success': False,
            'error': str(e)
        }, status=500)