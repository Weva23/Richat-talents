import re
import unicodedata
import requests
from bs4 import BeautifulSoup
from pathlib import Path
import html
import ftfy
from selenium.webdriver.common.action_chains import ActionChains
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from django.core.management.base import BaseCommand
from urllib.parse import urljoin
from datetime import datetime
import time
import socket
import logging
import traceback
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    NoSuchElementException, 
    TimeoutException,
    ElementClickInterceptedException,
    WebDriverException,
    StaleElementReferenceException
)
from webdriver_manager.chrome import ChromeDriverManager
import csv

# Configuration du logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Scrape Beta-Conseils, SNIM, RIMTIC, SOMELEC et Marchés Publics Mauritanie pour les appels d\'offres'

    def __init__(self):
        super().__init__()
        self.scraped_count = 0
        self.target_count = 300
        self.max_retries = 3
        self.delay_between_requests = 2
        self.session_restart_threshold = 25
        # Mots-clés de filtrage : si la liste est vide, aucun filtre n'est appliqué.
        # Peut être surchargée via --keywords "mot1,mot2,mot3"
        self.keywords = []
        # Mots à exclure : si la liste est vide, aucun filtre n'est appliqué.
        # Peut être surchargée via --exclude-keywords "mot1,mot2,mot3"
        self.exclude_keywords = []

    def normalize_text(self, text):
        """Supprime les accents et met en minuscule pour une comparaison robuste."""
        if not text:
            return ""
        text = unicodedata.normalize('NFKD', str(text))
        text = text.encode('ascii', 'ignore').decode('ascii')
        return text.lower()

    def matches_keywords(self, titre):
        """Retourne True si le titre contient au moins un des mots-clés définis.
        Si self.keywords est vide, retourne toujours True (pas de filtre)."""
        if not self.keywords:
            return True
        titre_normalized = self.normalize_text(titre)
        return any(self.normalize_text(kw) in titre_normalized for kw in self.keywords)

    def matches_exclude(self, titre):
        """
        Retourne True si le titre contient un des mots à exclure.
        Si self.exclude_keywords est vide, retourne False (pas d'exclusion).
        """
        if not self.exclude_keywords:
            return False
        titre_normalized = self.normalize_text(titre)
        return any(self.normalize_text(kw) in titre_normalized for kw in self.exclude_keywords)

    def add_arguments(self, parser):
        parser.add_argument(
            '--site',
            type=str,
            help='Scraper un site spécifique (are, beta, snim, rimtic, somelec, marchespublics, afd, banquemondiale, bm, all)',
            default='all'
        )
        parser.add_argument(
            '--keywords',
            type=str,
            help='Mots-clés séparés par des virgules pour ne garder que les titres correspondants (ex: "informatique,reseau,securite"). Si absent, aucun filtre.',
            default=''
        )
        parser.add_argument(
            '--exclude-keywords',
            type=str,
            help='Mots à ignorer, séparés par des virgules (ex: "materiaux,construction,plomberie,beton"). Si absent, aucun filtre.',
            default=''
        )
        parser.add_argument(
            '--import-to-db',
            action='store_true',
            help='Importe automatiquement les données scrappées dans la base de données après le scraping',
        )

    def handle(self, *args, **options):
        site = options['site'].lower() if options.get('site') else 'all'

        keywords_arg = options.get('keywords', '')
        if keywords_arg:
            self.keywords = [k.strip() for k in keywords_arg.split(',') if k.strip()]

        exclude_arg = options.get('exclude_keywords', '')
        if exclude_arg:
            self.exclude_keywords = [k.strip().lower() for k in exclude_arg.split(',') if k.strip()]

        import_to_db = options.get('import_to_db', False)

        self.stdout.write("🚀 Démarrage du scraping...")
        self.stdout.write(f"Site(s) ciblé(s): {site}")
        if self.keywords:
            self.stdout.write(f"🔎 Filtre mots-clés actif: {', '.join(self.keywords)}")
        else:
            self.stdout.write("🔎 Aucun filtre mots-clés (tous les résultats sont conservés)")
        if self.exclude_keywords:
            self.stdout.write(f"🚫 Mots exclus: {', '.join(self.exclude_keywords)}")
        else:
            self.stdout.write("🚫 Aucun mot exclu")
        if import_to_db:
            self.stdout.write("📤 L'import dans la base de données sera effectué automatiquement")
        self.stdout.write("Les résultats seront sauvegardés dans des fichiers séparés\n")
        
        if site == 'all' or site == 'rimtic':
            self.scrape_rimtic()
        if site == 'all' or site == 'somelec':
            self.scrape_somelec()
        if site == 'all' or site == 'marchespublics':
            self.scrape_marchespublics_mauritanie()
        if site == 'all' or site == 'beta':
            self.scrape_beta_conseils()
        if site == 'all' or site == 'snim':
            self.scrape_snim()
        if site == 'all' or site == 'afd':
            self.scrape_afd()
        if site == 'all' or site == "banquemondiale" or site == 'bm':
            self.scrape_banque_mondiale()
        if site == 'all' or site == 'enabel':
            self.scrape_enabel()
        
        self.stdout.write(self.style.SUCCESS("\n✅ Scraping terminé pour tous les sites sélectionnés!"))
        
        # ===== IMPORT DANS LA BASE DE DONNÉES =====
        if import_to_db:
            self.stdout.write("\n" + "=" * 60)
            self.stdout.write("📤 IMPORTATION DES DONNÉES DANS LA BASE DE DONNÉES")
            self.stdout.write("=" * 60)
            
            try:
                from django.core.management import call_command
                
                self.stdout.write(self.style.WARNING("⚠️ Cette opération va remplacer toutes les données existantes."))
                confirmation = input("Confirmer l'import ? (oui/non) : ")
                
                if confirmation.lower() == 'oui':
                    self.stdout.write("🔄 Importation en cours...")
                    call_command('import_scraped_data', drop=True)
                    self.stdout.write(self.style.SUCCESS("✅ Importation terminée avec succès !"))
                    self.stdout.write("💡 Les données sont maintenant disponibles dans l'API et l'interface admin.")
                else:
                    self.stdout.write(self.style.WARNING("⏭️ Import annulé par l'utilisateur"))
                    self.stdout.write("💡 Pour importer manuellement: python manage.py import_scraped_data --drop")
                    
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"❌ Erreur lors de l'import: {e}"))
                self.stdout.write("💡 Assurez-vous que le fichier import_scraped_data.py existe dans:")
                self.stdout.write("   Backend/consultants/management/commands/import_scraped_data.py")
                self.stdout.write("💡 Sinon, importez manuellement avec:")
                self.stdout.write("   python manage.py import_scraped_data --drop")

    def check_internet_connection(self):
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=5)
            return True
        except OSError:
            return False

    def clean_text(self, text):
        """Nettoyer le texte des espaces excessifs et caractères spéciaux"""
        if not text:
            return ""
        text = str(text)
        return " ".join(text.split()).strip()

    def clean_special_characters(self, text):
        if text is None:
            return None
        text = str(text)
        text = html.escape(text)
        text = ftfy.fix_text(text)
        return text

    def setup_chrome_driver(self):
        """Configuration du driver Chrome avec webdriver-manager"""
        try:
            options = Options()
            options.add_argument("--start-maximized")
            options.add_argument("--disable-infobars")
            options.add_argument("--disable-extensions")
            options.add_argument("--disable-notifications")
            options.add_argument("--disable-popup-blocking")
            options.add_argument("--headless")
            options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
            
            service = Service(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=options)
            driver.implicitly_wait(10)
            
            logger.info("✅ Driver Chrome configuré avec succès")
            return driver
        except Exception as e:
            logger.error(f"❌ Erreur configuration driver: {e}")
            raise

    def cleanup_driver(self, driver):
        """Nettoyer proprement le driver"""
        if driver:
            try:
                driver.quit()
                logger.info("🔒 Driver fermé proprement")
            except Exception as e:
                logger.warning(f"⚠️ Erreur fermeture driver: {e}")

    def load_all_offers(self, driver):
        """Fonction pour charger toutes les offres en cliquant sur 'Voir plus'"""
        last_count = 0
        same_count = 0
        max_attempts = 30
        
        for attempt in range(1, max_attempts + 1):
            current_offers = driver.find_elements(By.CSS_SELECTOR, "h2.text-sm.mb-2.pt-6.text-green-950")
            current_count = len(current_offers)
            
            self.stdout.write(f"📊 Offres chargées: {current_count} (tentative {attempt}/{max_attempts})")
            
            if current_count == last_count:
                same_count += 1
                if same_count >= 5:
                    self.stdout.write("🔴 Blocage détecté, tentative de déblocage...")
                    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                    time.sleep(3)
                    driver.execute_script("window.scrollTo(0, 0);")
                    time.sleep(2)
                    same_count = 0
            else:
                same_count = 0
                last_count = current_count
            
            try:
                buttons = WebDriverWait(driver, 15).until(
                    EC.presence_of_all_elements_located((By.XPATH, "//button[contains(., 'Voir plus')]"))
                )
                if buttons:
                    last_button = buttons[-1]
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'smooth'});", last_button)
                    time.sleep(1)
                    driver.execute_script("arguments[0].click();", last_button)
                    self.stdout.write(f"✅ Clic sur 'Voir plus' (tentative {attempt})")
                    time.sleep(3)
            except (NoSuchElementException, TimeoutException):
                self.stdout.write("ℹ️ Bouton 'Voir plus' non trouvé - fin du chargement")
                break
            except (ElementClickInterceptedException, StaleElementReferenceException):
                self.stdout.write("⚠️ Clic bloqué, tentative de récupération...")
                time.sleep(3)
                continue
            except Exception as e:
                self.stdout.write(f"❌ Erreur inattendue: {str(e)}")
                time.sleep(3)
                continue

    def scrape_marchespublics_mauritanie(self):
        """Scraping amélioré pour Marchés Publics Mauritanie"""
        self.stdout.write(self.style.SUCCESS("\n🔍 Démarrage du scraping Marchés Publics Mauritanie..."))
        self.stdout.write(f"🎯 Objectif minimum: {self.target_count} appels d'offres\n")
        
        OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'marchespublics_mauritanie.xlsx'
        OUTPUT_FILE.parent.mkdir(exist_ok=True)

        driver = None
        workbook = None
        worksheet = None
        
        try:
            # Configuration du driver
            driver = self.setup_chrome_driver()
            
            # Configuration Excel
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.title = "Marchés Publics"
            
            # En-têtes avec les champs demandés
            headers = [
                "titre", 
                "date_de_publication", 
                "client", 
                "type_d_appel_d_offre",
                "date_limite", 
                "documents", 
                "lien_site"
            ]
            
            # Formatage des en-têtes
            for col, header in enumerate(headers, 1):
                cell = worksheet.cell(row=1, column=col, value=header)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Largeurs des colonnes
            column_widths = [50, 50, 50, 50, 50, 50, 50]
            for col, width in enumerate(column_widths, 1):
                worksheet.column_dimensions[worksheet.cell(row=1, column=col).column_letter].width = width

            # Accès au site
            url = "https://marchespublics.gov.mr/marchespublics"
            self.stdout.write(f"🌐 Accès à {url}...")
            driver.get(url)
            
            # Attendre le chargement initial
            WebDriverWait(driver, 30).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "div.bg-white")))
            
            # Gestion des cookies
            try:
                cookie_btn = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Accepter') or contains(., 'OK')]")))
                cookie_btn.click()
                self.stdout.write("✅ Cookies acceptés")
                time.sleep(1)
            except Exception:
                self.stdout.write("⚠️ Pas de popup cookies trouvée")

            # Charger toutes les offres
            self.load_all_offers(driver)
            
            # Extraire les données
            soup = BeautifulSoup(driver.page_source, 'html.parser')
            offers = soup.find_all('div', class_='bg-white')
            self.stdout.write(f"📊 Nombre total d'offres trouvées: {len(offers)}")
            
            for offer in offers:
                if self.scraped_count == self.target_count:
                    break
                    
                try:
                    # Titre et lien
                    title_element = offer.find('h2', class_=lambda x: x and 'text-sm' in str(x))
                    if not title_element:
                        continue
                        
                    title = self.clean_text(title_element.get_text())
                    link = offer.find('a', href=True)
                    link = link['href'] if link else "N/A"
                    if link != "N/A" and not link.startswith('http'):
                        link = f"https://marchespublics.gov.mr{link}"

                    # Extraire le texte complet du conteneur
                    container_text = offer.get_text()
                    clean_text = self.clean_text(container_text)

                    # Nettoyer le texte des éléments de navigation
                    navigation_keywords = [
                        'Accueil', 'Marchés Publics', 'Filtrer par', 'Se connecter',
                        'Publications', 'Recours', 'Lois', 'Régulation', 'العربية',
                        'Open menu', 'Fermer', 'Retour', 'Menu'
                    ]
                    for keyword in navigation_keywords:
                        clean_text = clean_text.replace(keyword, '')
                    clean_text = re.sub(r'\s+', ' ', clean_text).strip()

                    # Client (Autorité contractante)
                    client = "N/A"
                    client_patterns = [
                        r'Autorité contractante\s*:\s*([^\n]+)',
                        r'Maître d\'ouvrage\s*:\s*([^\n]+)',
                        r'Client\s*:\s*([^\n]+)',
                        r'Organisme\s*:\s*([^\n]+)',
                        r'(Ministère\s+[^\n]+)',
                        r'(Direction\s+[^\n]+)',
                        r'(Société\s+[^\n]+)',
                        r'Autorité\s*:\s*([^\n]+)'
                    ]
                    
                    for pattern in client_patterns:
                        match = re.search(pattern, clean_text, re.IGNORECASE)
                        if match:
                            client = self.clean_text(match.group(1))
                            client = re.sub(r'(Type|Types).*', '', client, flags=re.IGNORECASE).strip()
                            client = re.sub(r'Date.*', '', client).strip()
                            break

                    # Type d'appel d'offre
                    market_type = "N/A"
                    type_patterns = [
                        r'Type[s]? de[s]? marché[s]?\s*:\s*([^\n]+)',
                        r'Type[s]?\s*:\s*([^\n]+)',
                        r'Nature\s*:\s*([^\n]+)',
                        r'Catégorie\s*:\s*([^\n]+)'
                    ]
                    
                    for pattern in type_patterns:
                        match = re.search(pattern, clean_text, re.IGNORECASE)
                        if match:
                            market_type = self.clean_text(match.group(1))
                            market_type = re.sub(r'Date.*', '', market_type).strip()
                            market_type = re.sub(r'voir.*', '', market_type, flags=re.IGNORECASE).strip()
                            break

                    if market_type == "N/A":
                        type_mapping = {
                            'travaux': 'Travaux',
                            'fourniture': 'Fournitures',
                            'service': 'Services',
                            'étude': 'Études',
                            'prestation': 'Services',
                            'consultation': 'Consultation',
                            'recrutement': 'Recrutement',
                            'intellectuel': 'Prestations intellectuelles',
                            'matériel': 'Fournitures'
                        }
                        
                        for keyword, mtype in type_mapping.items():
                            if keyword in clean_text.lower():
                                market_type = mtype
                                break

                    # Dates
                    dates = re.findall(r'\d{1,2}/\d{1,2}/\d{2,4}', clean_text)
                    date_pub = dates[0] if dates else "N/A"
                    date_limite = dates[1] if len(dates) > 1 else "N/A"

                    # Documents
                    documents = "N/A"
                    doc_sections = offer.find_all(['p', 'div'], class_=lambda x: x and 'document' in str(x).lower())
                    if doc_sections:
                        doc_texts = [self.clean_text(s.get_text()) for s in doc_sections]
                        documents = " | ".join([d for d in doc_texts if d != "N/A" and len(d) > 10])
                    else:
                        paragraphs = offer.find_all('p')
                        meaningful_paragraphs = []
                        for p in paragraphs[:4]:
                            text = self.clean_text(p.get_text())
                            if text != "N/A" and len(text) > 20 and not any(kw in text.lower() for kw in ['date', 'type', 'autorité']):
                                meaningful_paragraphs.append(text)
                        
                        if meaningful_paragraphs:
                            documents = " | ".join(meaningful_paragraphs[:2])

                    # Filtre mots-clés : on ignore l'offre si le titre ne matche pas
                    if not self.matches_keywords(title):
                        continue

                    # Filtre d'exclusion : on ignore l'offre si le titre contient un mot exclu
                    if self.matches_exclude(title):
                        self.stdout.write(f"   ⏭️ Offre ignorée (contient un mot exclu): {title[:50]}...")
                        continue

                    # Ajouter les données à la feuille Excel
                    worksheet.append([
                        title,
                        date_pub,
                        client,
                        market_type,
                        date_limite,
                        documents if documents else "N/A",
                        link
                    ])

                    self.scraped_count += 1
                    self.stdout.write(f"✅ Offre {self.scraped_count}: {title[:50]}...")
                    self.stdout.write(f"   Client: {client}")
                    self.stdout.write(f"   Type: {market_type}")
                    self.stdout.write(f"   Publié: {date_pub}")
                    self.stdout.write(f"   Limite: {date_limite}")
                    
                    if self.scraped_count % 20 == 0:
                        self.stdout.write(f"📊 Progression: {self.scraped_count} offres traitées")
                    
                    # Sauvegarde périodique
                    if self.scraped_count % 10 == 0:
                        workbook.save(OUTPUT_FILE)
                        
                except Exception as e:
                    self.stdout.write(f"⚠️ Erreur lors du traitement d'une offre: {e}")
                    continue

            # Sauvegarde finale
            workbook.save(OUTPUT_FILE)
            self.stdout.write(self.style.SUCCESS(
                f"\n🎉 Scraping Marchés Publics terminé avec succès!\n"
                f"📊 Total offres enregistrées: {self.scraped_count}\n"
                f"📁 Fichier généré: {OUTPUT_FILE}"
            ))
            
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"❌ Erreur globale Marchés Publics: {e}"))
            traceback.print_exc()
        finally:
            if workbook:
                try:
                    workbook.save(OUTPUT_FILE)
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f"❌ Erreur sauvegarde finale: {e}"))
            self.cleanup_driver(driver)

    def scrape_beta_conseils(self):
        """Fonction de scraping pour Beta-Conseils"""
        self.stdout.write("\n🔍 Démarrage du scraping Beta-Conseils...")
        
        OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'betaconseils.xlsx'
        OUTPUT_FILE.parent.mkdir(exist_ok=True)

        BASE_URL = "https://beta-conseils.com"
        START_URL = BASE_URL + "/appels-offres"
        HEADERS = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3"
        }
        DELAY_BETWEEN_REQUESTS = 1

        def get_offer_types(url):
            if not self.check_internet_connection():
                self.stdout.write("❌ Aucun accès Internet.")
                return []
            
            try:
                response = requests.get(url, headers=HEADERS, timeout=10)
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
                offer_types_section = soup.find('div', class_='card-body')

                if not offer_types_section:
                    self.stdout.write("❌ Section des types d'offres introuvable.")
                    return []

                offer_types = []
                for item in offer_types_section.find_all('li', class_='d-inline-block'):
                    link = item.find('a', class_='text-white')
                    if not link:
                        continue
                    type_name = link.text.strip()
                    if type_name.lower().startswith("tous"):
                        continue
                    endpoint = link.get('href')
                    if endpoint:
                        offer_types.append((type_name, endpoint))
                return offer_types

            except requests.RequestException as e:
                self.stdout.write(f"❌ Erreur récupération des types : {e}")
                return []

        def scrape_offer_details(detail_url):
            try:
                response = requests.get(detail_url, headers=HEADERS, timeout=10)
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
                
                pub_date = "N/A"
                short_info = soup.find('div', class_='job-short-info')
                if short_info:
                    date_label = short_info.find('h1', class_='text-dark h5', string='Date de publication')
                    if date_label:
                        date_item = date_label.find_next('li')
                        if date_item:
                            pub_date = date_item.get_text(strip=True)
                
                if pub_date == "N/A":
                    pub_date_tag = soup.find('p', class_='alert alert-info print')
                    if pub_date_tag:
                        pub_date = pub_date_tag.get_text(strip=True)
                        pub_date = pub_date.replace("Date de publication:", "").strip()
                
                if pub_date == "N/A":
                    all_dates = soup.find_all(text=lambda t: 'publication' in str(t).lower())
                    for date_text in all_dates:
                        if 'publication' in date_text.lower():
                            pub_date = date_text.strip()
                            break
                
                return self.clean_special_characters(pub_date)

            except requests.RequestException as e:
                self.stdout.write(f"⚠️ Erreur lors de l'accès à la page détaillée: {detail_url} - {e}")
                return "N/A"

        def scrape_offers(url, offer_type, sheet):
            try:
                response = requests.get(url, headers=HEADERS, timeout=10)
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
                offers = soup.find_all('div', class_='job-ad-item')

                if not offers:
                    self.stdout.write(f"⚠️ Aucune offre trouvée pour : {offer_type}")
                    return

                for offer in offers:
                    title_tag = offer.find('a', class_='job-title hover-blue')
                    client_tag = offer.find('a', class_='text-success d-inline-block mt-1')
                    deadline_tag = offer.find('a', class_='text-danger-2')
                    
                    title = self.clean_special_characters(title_tag.text.strip()) if title_tag else "N/A"
                    client = self.clean_special_characters(client_tag.text.strip()) if client_tag else "N/A"
                    deadline = " ".join(deadline_tag.stripped_strings) if deadline_tag else "N/A"
                    deadline = self.clean_special_characters(deadline)
                    
                    detail_url = BASE_URL + title_tag['href'] if title_tag and title_tag.has_attr('href') else "N/A"
                    
                    pub_date = "N/A"
                    if detail_url != "N/A":
                        pub_date = scrape_offer_details(detail_url)
                        time.sleep(DELAY_BETWEEN_REQUESTS)
                    
                    # Filtre mots-clés : on ignore l'offre si le titre ne matche pas
                    if not self.matches_keywords(title):
                        continue

                    # Filtre d'exclusion : on ignore l'offre si le titre contient un mot exclu
                    if self.matches_exclude(title):
                        self.stdout.write(f"   ⏭️ Offre ignorée (contient un mot exclu): {title[:50]}...")
                        continue

                    sheet.append([
                        title, pub_date, client, offer_type, deadline, "N/A", detail_url
                    ])

                    self.stdout.write(f"✅ {title[:50]}... | Client: {client} | Publié: {pub_date} | Clôture: {deadline}")

            except requests.RequestException as e:
                self.stdout.write(f"❌ Erreur scraping {offer_type} : {e}")

        if not self.check_internet_connection():
            self.stdout.write("❌ Pas de connexion Internet disponible.")
            return

        try:
            requests.get(BASE_URL, headers=HEADERS, timeout=10)
        except requests.RequestException as e:
            self.stdout.write(f"❌ Site inaccessible : {BASE_URL}\nDétails : {e}")
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Appels d'offres"
        ws.append([
            "titre", "date_de_publication", "client", "type_d_appel_d_offre",
            "date_limite", "documents", "lien_site"
        ])

        offer_types = get_offer_types(START_URL)

        if not offer_types:
            self.stdout.write("❌ Aucun type d'offre récupéré.")
        else:
            for offer_type, endpoint in offer_types:
                url = BASE_URL + endpoint
                self.stdout.write(f"\n🔍 Scraping des offres pour : {offer_type}")
                scrape_offers(url, offer_type, ws)
                self.stdout.write("--------------------------------------------------")

        try:
            wb.save(OUTPUT_FILE)
            self.stdout.write(self.style.SUCCESS(f"\n✅ Résultat Beta-Conseils enregistré dans '{OUTPUT_FILE}'."))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"❌ Erreur sauvegarde Excel : {e}"))

    def scrape_snim(self):
        """Fonction de scraping pour SNIM"""
        self.stdout.write("\n🔍 Démarrage du scraping SNIM...")
        
        OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'snim_offres.xlsx'
        OUTPUT_FILE.parent.mkdir(exist_ok=True)

        wb = Workbook()
        ws = wb.active
        ws.title = "Appels d'offres SNIM"
        ws.append([
            "titre", "date_de_publication", "client", "type_d_appel_d_offre",
            "date_limite", "documents", "lien_site"
        ])

        BASE_URL = "https://www.snim.com"

        try:
            page_number = 0
            while True:
                url = f"{BASE_URL}/fr/ap-v?page={page_number}"
                self.stdout.write(f"Scraping page {page_number}...")

                response = requests.get(url, timeout=10)
                response.raise_for_status()

                soup = BeautifulSoup(response.text, 'html.parser')
                table = soup.find('table', class_='cols-3')

                if not table:
                    self.stdout.write("Fin de la pagination.")
                    break

                rows = table.find_all('tr', class_='apel')
                if len(rows) == 0:
                    self.stdout.write("Aucune donnée trouvée sur cette page.")
                    break

                for row in rows:
                    try:
                        cells = row.find_all('td')
                        if len(cells) >= 3:
                            titre_el = cells[0].find('a')
                            titre = self.clean_special_characters(titre_el.text.strip()) if titre_el else self.clean_special_characters(cells[0].text.strip())
                            lien_site = BASE_URL + titre_el['href'] if titre_el and titre_el.has_attr('href') else "N/A"

                            date_publication = self.clean_special_characters(cells[1].text.strip())
                            date_limite = self.clean_special_characters(cells[2].text.strip())
                            
                            client = "SNIM"
                            type_appel = "N/A"
                            documents = "N/A"

                            # Filtre mots-clés : on ignore l'offre si le titre ne matche pas
                            if not self.matches_keywords(titre):
                                continue

                            # Filtre d'exclusion : on ignore l'offre si le titre contient un mot exclu
                            if self.matches_exclude(titre):
                                self.stdout.write(f"   ⏭️ Offre ignorée (contient un mot exclu): {titre[:50]}...")
                                continue

                            ws.append([
                                titre,
                                date_publication,
                                client,
                                type_appel,
                                date_limite,
                                documents,
                                lien_site
                            ])

                            self.stdout.write(f"Ajouté: {titre[:30]}... | Pub: {date_publication} | Clôture: {date_limite}")

                    except Exception as e:
                        self.stdout.write(f"Erreur sur une ligne: {e}")

                page_number += 1

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Erreur majeure SNIM: {e}"))

        finally:
            wb.save(OUTPUT_FILE)
            self.stdout.write(self.style.SUCCESS(
                f"✅ Fichier Excel SNIM généré: {OUTPUT_FILE}\n"
                f"Contient tous les champs demandés."
            ))

    def scrape_rimtic(self):
        """Fonction de scraping pour RIMTIC avec Selenium"""
        self.stdout.write("\n🔍 Démarrage du scraping RIMTIC...")
        
        OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'rimtic.xlsx'
        OUTPUT_FILE.parent.mkdir(exist_ok=True)

        # Configuration du navigateur
        chrome_options = Options()
        chrome_options.add_argument('--ignore-certificate-errors')
        chrome_options.add_argument('--headless')
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')

        driver = webdriver.Chrome(options=chrome_options)

        try:
            driver.get("https://rimtic.com/")
            WebDriverWait(driver, 30).until(
                EC.presence_of_element_located((By.TAG_NAME, "body"))
            )
            
            try:
                tab_offres = WebDriverWait(driver, 20).until(
                    EC.element_to_be_clickable((By.ID, "controlled-tab-example-tab-AppelsOffres"))
                )
                driver.execute_script("arguments[0].click();", tab_offres)
                self.stdout.write("Navigation vers les Appels d'Offres réussie")
            except TimeoutException:
                self.stdout.write("Échec de la navigation vers les Appels d'Offres")
                return

            time.sleep(3)

            offer_urls = []
            offer_elements = WebDriverWait(driver, 20).until(
                EC.presence_of_all_elements_located((By.XPATH, "//a[contains(@href, '/fr/appel-offres/')]"))
            )
            
            for elem in offer_elements:
                url = elem.get_attribute('href')
                if url and url not in offer_urls:
                    offer_urls.append(url)
            
            self.stdout.write(f"Nombre d'offres trouvées: {len(offer_urls)}")

            wb = Workbook()
            ws = wb.active
            ws.title = "Appels d'offres RIMTIC"
            ws.append([
                "titre", "date_de_publication", "client", "type_d_appel_d_offre",
                "date_limite", "documents", "lien_site"
            ])

            for url in offer_urls:
                try:
                    driver.get(url)
                    WebDriverWait(driver, 20).until(
                        EC.presence_of_element_located((By.TAG_NAME, 'body'))
                    )
                    time.sleep(1)

                    data = {
                        'titre': "N/A",
                        'date_publication': "N/A",
                        'client': "N/A",
                        'type': "N/A",
                        'date_limite': "N/A",
                        'documents': "N/A",
                        'lien_site': url
                    }

                    try:
                        titre_elem = WebDriverWait(driver, 10).until(
                            EC.presence_of_element_located((By.XPATH, 
                                "//div[contains(@class, 'dangerouslySetInnerHTML') and "
                                "contains(@style, 'text-align: center')]"))
                        )
                        data['titre'] = self.clean_special_characters(titre_elem.text)
                    except (NoSuchElementException, TimeoutException):
                        self.stdout.write(f"⚠️ Titre non trouvé pour {url}")

                    try:
                        client_elem = WebDriverWait(driver, 5).until(
                            EC.presence_of_element_located((By.XPATH,
                                "//p[contains(@class, 'fontAlmari') and "
                                "contains(@style, 'text-align: center')]"))
                        )
                        data['client'] = self.clean_special_characters(client_elem.text)
                    except (NoSuchElementException, TimeoutException):
                        try:
                            img_elem = WebDriverWait(driver, 5).until(
                                EC.presence_of_element_located((By.XPATH,
                                    "//img[contains(@src, 'storage/images')]"))
                            )
                            data['client'] = self.clean_special_characters(img_elem.get_attribute('alt'))
                        except (NoSuchElementException, TimeoutException):
                            data['client'] = "RIMTIC"

                    try:
                        date_limite_elem = WebDriverWait(driver, 5).until(
                            EC.presence_of_element_located((By.XPATH,
                                "//p[contains(., 'Limite :')]/span"))
                        )
                        data['date_limite'] = self.clean_special_characters(date_limite_elem.text)
                    except (NoSuchElementException, TimeoutException):
                        pass

                    try:
                        publie_le_elem = WebDriverWait(driver, 5).until(
                            EC.presence_of_element_located((By.XPATH,
                                "//div[contains(@class, 'div-partager')]//"
                                "div[contains(., 'Publié le :')]"))
                        )
                        data['date_publication'] = self.clean_special_characters(
                            publie_le_elem.text.split(':')[-1].strip())
                    except (NoSuchElementException, TimeoutException):
                        pass

                    try:
                        pdf_elements = WebDriverWait(driver, 5).until(
                            EC.presence_of_all_elements_located((By.XPATH,
                                "//a[contains(@href, '.pdf') and "
                                "contains(@href, 'storage/documents')]"))
                        )
                        pdf_links = [elem.get_attribute('href') for elem in pdf_elements if elem.get_attribute('href')]
                        data['documents'] = ", ".join(pdf_links) if pdf_links else "N/A"
                    except (NoSuchElementException, TimeoutException):
                        pass

                    if data['titre'] != "N/A":
                        titre_lower = data['titre'].lower()
                        if any(word in titre_lower for word in ["consultation", "consultant", "étude"]):
                            data['type'] = "Consultation"
                        elif "avis" in titre_lower:
                            data['type'] = "Avis d'appel d'offres"

                    # Filtre mots-clés : on ignore l'offre si le titre ne matche pas
                    if not self.matches_keywords(data['titre']):
                        continue

                    # Filtre d'exclusion : on ignore l'offre si le titre contient un mot exclu
                    if self.matches_exclude(data['titre']):
                        self.stdout.write(f"   ⏭️ Offre ignorée (contient un mot exclu): {data['titre'][:50]}...")
                        continue

                    ws.append([
                        data['titre'],
                        data['date_publication'],
                        data['client'],
                        data['type'],
                        data['date_limite'],
                        data['documents'],
                        data['lien_site']
                    ])

                    self.stdout.write("\n" + "="*50)
                    self.stdout.write(f"Titre: {data['titre']}")
                    self.stdout.write(f"Client: {data['client']}")
                    self.stdout.write(f"Type: {data['type']}")
                    self.stdout.write(f"Publié le: {data['date_publication']}")
                    self.stdout.write(f"Date limite: {data['date_limite']}")
                    self.stdout.write(f"Documents: {data['documents']}")
                    self.stdout.write(f"Lien: {data['lien_site']}")
                    self.stdout.write("="*50)

                except Exception as e:
                    self.stdout.write(f"\n⚠️ Erreur sur la page {url} : {str(e)}")
                    continue

            wb.save(OUTPUT_FILE)
            self.stdout.write(self.style.SUCCESS(
                f"\n✅ Scraping RIMTIC terminé! {len(offer_urls)} appels d'offres enregistrés dans: {OUTPUT_FILE}"))

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"❌ Erreur globale RIMTIC : {str(e)}"))
        finally:
            driver.quit()

    def scrape_somelec(self):
        """Fonction de scraping pour SOMELEC avec Selenium"""
        self.stdout.write("\n🔍 Démarrage du scraping SOMELEC...")
        
        OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'somelec.xlsx'
        OUTPUT_FILE.parent.mkdir(exist_ok=True)

        chrome_options = Options()
        chrome_options.add_argument('--ignore-certificate-errors')
        chrome_options.add_argument('--headless')
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')

        driver = webdriver.Chrome(options=chrome_options)
        BASE_URL = "https://somelec.mr"

        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "Appels d'offres SOMELEC"
            ws.append([
                "titre", "date_de_publication", "client", "type_d_appel_d_offre",
                "date_limite", "documents", "lien_site"
            ])

            page_number = 0
            while True:
                url = f"{BASE_URL}/?q=ap&page={page_number}"
                self.stdout.write(f"Accès à la page {page_number}...")
                driver.get(url)

                try:
                    WebDriverWait(driver, 30).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, "article.node-content"))
                    )
                except TimeoutException:
                    self.stdout.write("Timeout lors du chargement des articles.")
                    break

                articles = driver.find_elements(By.CSS_SELECTOR, "article.node-content")
                self.stdout.write(f"Articles trouvés : {len(articles)}")

                if len(articles) == 0:
                    self.stdout.write("Fin de la pagination.")
                    break

                for article in articles:
                    try:
                        titre_element = article.find_element(By.CSS_SELECTOR, "h2.title a")
                        titre = self.clean_special_characters(titre_element.text)
                        detail_url = urljoin(BASE_URL, titre_element.get_attribute("href"))
                        
                        self.stdout.write(f"Accès à la page de détails: {detail_url}")
                        driver.get(detail_url)
                        
                        data = {
                            "titre": titre,
                            "date_de_publication": "N/A",
                            "client": "SOMELEC",
                            "type_d_appel_d_offre": "N/A",
                            "date_limite": "N/A",
                            "documents": [],
                            "lien_site": detail_url
                        }
                        
                        try:
                            WebDriverWait(driver, 30).until(
                                EC.presence_of_element_located((By.CSS_SELECTOR, "span.date"))
                            )
                            
                            date_selectors = [
                                "span.date",
                                ".submitted .date",
                                ".field-name-post-date",
                                "footer .date",
                                ".node-submitted .date"
                            ]
                            for selector in date_selectors:
                                try:
                                    date_element = driver.find_element(By.CSS_SELECTOR, selector)
                                    date_text = self.clean_special_characters(date_element.text)
                                    if date_text and date_text != "N/A":
                                        data["date_de_publication"] = date_text
                                        break
                                except NoSuchElementException:
                                    continue
                            
                            try:
                                fichiers = driver.find_elements(
                                    By.CSS_SELECTOR, 
                                    ".field-name-field-fichiers-joints a[href$='.pdf']"
                                )
                                data["documents"] = ", ".join(
                                    [urljoin(BASE_URL, f.get_attribute("href")) for f in fichiers]
                                ) if fichiers else "N/A"
                            except NoSuchElementException:
                                data["documents"] = "N/A"
                            
                            if any(mot in data["titre"].lower() for mot in ["consultation", "étude", "avis"]):
                                data["type_d_appel_d_offre"] = "Consultation" if "consultation" in data["titre"].lower() else "Avis d'appel d'offres"
                            
                        except TimeoutException:
                            self.stdout.write("Timeout lors du chargement de la page de détails.")
                        
                        self.stdout.write("\n" + "="*50)
                        self.stdout.write(f"Titre: {data['titre']}")
                        self.stdout.write(f"Date publication: {data['date_de_publication']}")
                        self.stdout.write(f"Client: {data['client']}")
                        self.stdout.write(f"Type: {data['type_d_appel_d_offre']}")
                        self.stdout.write(f"Date limite: {data['date_limite']}")
                        self.stdout.write(f"Documents: {data['documents']}")
                        self.stdout.write(f"Lien: {data['lien_site']}")
                        self.stdout.write("="*50)

                        # Filtre mots-clés : on ignore l'offre si le titre ne matche pas
                        if not self.matches_keywords(data["titre"]):
                            continue

                        # Filtre d'exclusion : on ignore l'offre si le titre contient un mot exclu
                        if self.matches_exclude(data["titre"]):
                            self.stdout.write(f"   ⏭️ Offre ignorée (contient un mot exclu): {data['titre'][:50]}...")
                            continue

                        ws.append([
                            data["titre"],
                            data["date_de_publication"],
                            data["client"],
                            data["type_d_appel_d_offre"],
                            data["date_limite"],
                            data["documents"],
                            data["lien_site"]
                        ])
                        
                        driver.back()
                        WebDriverWait(driver, 30).until(
                            EC.presence_of_element_located((By.CSS_SELECTOR, "article.node-content"))
                        )
                        
                    except NoSuchElementException as e:
                        self.stdout.write(f"Élément manquant: {str(e)}")
                    except Exception as e:
                        self.stdout.write(f"Erreur lors du traitement de l'article: {str(e)}")
                
                try:
                    next_page = driver.find_element(By.CSS_SELECTOR, "li.pager-next a")
                    page_number += 1
                except NoSuchElementException:
                    self.stdout.write("Pas de page suivante.")
                    break

            wb.save(OUTPUT_FILE)
            self.stdout.write(self.style.SUCCESS(
                f"\nScraping SOMELEC terminé! Données enregistrées dans: {OUTPUT_FILE}"))
    
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Erreur globale SOMELEC: {str(e)}"))
        finally:
            driver.quit()
            
    def scrape_afd(self):
      """Scraping pour l'AFD (Agence Française de Développement)"""
      self.stdout.write("\n🔍 Démarrage du scraping AFD...")
    
      OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'afd.xlsx'
      OUTPUT_FILE.parent.mkdir(exist_ok=True)

      workbook = Workbook()
      worksheet = workbook.active
      worksheet.title = "Appels d'offres AFD"
      
      # En-têtes
      headers = [
          "titre", 
          "date_de_publication", 
          "client", 
          "type_d_appel_d_offre",
          "date_limite", 
          "documents", 
          "lien_site"
      ]
      
      for col, header in enumerate(headers, 1):
          cell = worksheet.cell(row=1, column=col, value=header)
          cell.font = Font(bold=True, color="FFFFFF")
          cell.fill = PatternFill(start_color="0055A4", end_color="0055A4", fill_type="solid")
          cell.alignment = Alignment(horizontal="center", vertical="center")
  
      base_url = "https://afd.dgmarket.com/tenders/brandedNoticeList.do"
      headers_req = {
          "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
      }
      
      page = 1
      max_pages = 10
      total_offers = 0
      
      while page <= max_pages:
          try:
              self.stdout.write(f"📄 Scraping page {page}...")
              
              if page == 1:
                  url = base_url
              else:
                  url = f"{base_url}?page={page}"
              
              response = requests.get(url, headers=headers_req, timeout=15)
              response.raise_for_status()
              
              soup = BeautifulSoup(response.text, 'html.parser')
              
              # ✅ CHERCHER TOUS LES TABLEAUX
              all_tables = soup.find_all('table')
              self.stdout.write(f"   {len(all_tables)} tableau(x) trouvé(s)")
              
              found_offers = False
              
              for table_idx, table in enumerate(all_tables):
                  rows = table.find_all('tr')
                  
                  if len(rows) <= 1:
                      continue
                  
                  # Vérifier si la première ligne ressemble à un en-tête
                  first_row_text = rows[0].get_text(strip=True).lower()
                  if any(word in first_row_text for word in ['titre', 'title', 'pays', 'country', 'publié', 'date']):
                      self.stdout.write(f"   ✅ Tableau {table_idx+1} identifié comme liste d'offres")
                      
                      for row in rows[1:]:
                          cells = row.find_all('td')
                          if len(cells) < 4:
                              continue
                          
                          try:
                            # Extraire les données
                              titre = self.clean_text(cells[0].text) if len(cells) > 0 else "N/A"
                            
                              # Si le titre est vide, essayer la cellule suivante
                              if titre == "N/A" or len(titre) < 5:
                                  titre = self.clean_text(cells[1].text) if len(cells) > 1 else "N/A"
                            
                              if not titre or titre == "N/A" or len(titre) < 5:
                                  continue
                             
                              # Filtres
                              if not self.matches_keywords(titre):
                                  continue
                              if self.matches_exclude(titre):
                                  continue
                              
                              date_pub = self.clean_text(cells[2].text) if len(cells) > 2 else "N/A"
                              date_limite = self.clean_text(cells[3].text) if len(cells) > 3 else "N/A"
                              
                              worksheet.append([
                                  titre,
                                  date_pub,
                                  "AFD",
                                  self._detect_type_from_title(titre),
                                  date_limite,
                                  "N/A",
                                  "N/A"
                              ])
                              
                              total_offers += 1
                              found_offers = True
                              self.scraped_count += 1
                              self.stdout.write(f"✅ Offre {self.scraped_count}: {titre[:50]}...")
                              
                          except Exception as e:
                              self.stdout.write(f"⚠️ Erreur ligne: {e}")
                              continue
                      
                      if found_offers:
                          break  # Sortir de la boucle des tableaux
            
              self.stdout.write(f"📊 Page {page}: {total_offers} offres trouvées")
              if not found_offers and page > 1:
                  self.stdout.write("ℹ️ Aucune offre trouvée, arrêt.")
                  break
              next_link = soup.find('a', string=re.compile(r'Suivant|Next|›|>'))
              if not next_link:
                  self.stdout.write("ℹ️ Fin de la pagination.")
                  break
              page += 1
              time.sleep(1.5)
              
          except Exception as e:
              self.stdout.write(f"❌ Erreur page {page}: {e}")
              break
          workbook.save(OUTPUT_FILE)
          self.stdout.write(self.style.SUCCESS(
              f"\n🎉 Scraping AFD terminé!\n"
              f"📊 Total offres: {total_offers}\n"
              f"📁 Fichier: {OUTPUT_FILE}"
              ))
  
    def _format_date_afd(self, date_str):
      """
      Convertit une date du format 'Jul 29, 2026' en '29/07/2026'
      """
      if not date_str or date_str == "N/A" or len(date_str) < 5:
          return "N/A"
      try:
          # Mois en anglais vers français
          months = {
              'Jan': '01', 'Feb': '02', 'Mar': '03', 'Apr': '04',
              'May': '05', 'Jun': '06', 'Jul': '07', 'Aug': '08',
              'Sep': '09', 'Oct': '10', 'Nov': '11', 'Dec': '12'
          }
        
          date_clean = date_str.strip()
        
          for eng, num in months.items():
              if eng in date_clean:
                  date_clean = date_clean.replace(eng, num)
                  break
        
          date_clean = date_clean.replace(',', '').strip()
          parts = date_clean.split()
        
          if len(parts) == 3:
              if parts[0].isdigit():
                  jour = parts[0].zfill(2)
                  mois = parts[1] if len(parts[1]) == 2 else parts[1]
                  annee = parts[2]
                  return f"{jour}/{mois}/{annee}"
              else:
                  if len(parts) >= 3:
                      jour = parts[1].zfill(2) if parts[1].isdigit() else parts[0].zfill(2)
                      mois = parts[0] if parts[0].isdigit() else parts[1]
                      annee = parts[2]
                      return f"{jour}/{mois}/{annee}"
          
          return date_str
          
      except Exception as e:
          self.stdout.write(f"⚠️ Erreur formatage date '{date_str}': {e}")
          return date_str
  
    def _detect_type_from_title(self, title):
      """
      Détecte le type d'appel d'offres à partir du titre
      """
      if not title:
          return "N/A"
    
      title_lower = title.lower()
    
      if any(word in title_lower for word in ['consultant', 'consulting', 'étude', 'étude', 'expertise', 'audit']):
          return 'Consultation'
      elif any(word in title_lower for word in ['fourniture', 'supply', 'achat', 'acquisition', 'matériel', 'équipement']):
          return 'Fournitures'
      elif any(word in title_lower for word in ['travaux', 'works', 'construction', 'aménagement', 'infrastructure']):
          return 'Travaux'
      elif any(word in title_lower for word in ['service', 'prestation', 'maintenance', 'assistance', 'support']):
          return 'Services'
      elif any(word in title_lower for word in ['appel d\'offres', 'appel d\'offre', 'tender']):
          return 'Appel d\'offres'
      else:
          return 'Autre'
    
    def scrape_banque_mondiale(self):
      """Scraping pour la Banque Mondiale avec Selenium et pagination"""
      self.stdout.write("\n🔍 Démarrage du scraping Banque Mondiale...")
    
      OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'banque_mondiale.xlsx'
      OUTPUT_FILE.parent.mkdir(exist_ok=True)

      driver = None
      workbook = None
      worksheet = None
      total_offers = 0
      page = 1
    
      try:
          # Configuration du driver
          driver = self.setup_chrome_driver()
        
          # Configuration Excel
          workbook = Workbook()
          worksheet = workbook.active
          worksheet.title = "Appels d'offres BM"
          
          # En-têtes
          headers = [
              "titre", 
              "date_de_publication", 
              "client", 
              "type_d_appel_d_offre",
              "date_limite", 
              "documents", 
              "lien_site"
          ]
          
          for col, header in enumerate(headers, 1):
              cell = worksheet.cell(row=1, column=col, value=header)
              cell.font = Font(bold=True, color="FFFFFF")
              cell.fill = PatternFill(start_color="1A3C6E", end_color="1A3C6E", fill_type="solid")
              cell.alignment = Alignment(horizontal="center", vertical="center")
          
          # Largeurs des colonnes
          column_widths = [60, 25, 30, 35, 25, 40, 50]
          for col, width in enumerate(column_widths, 1):
              worksheet.column_dimensions[worksheet.cell(row=1, column=col).column_letter].width = width
  
          # ✅ BOUCLE SUR TOUTES LES PAGES
          while True:
              # Construction de l'URL avec pagination
              if page == 1:
                  url = "https://projects.banquemondiale.org/fr/projects-operations/procurement?srce=both"
              else:
                  url = f"https://projects.banquemondiale.org/fr/projects-operations/procurement?page={page}&srce=both"
                
              self.stdout.write(f"🌐 Accès à la page {page}...")
              driver.get(url)
              
              # Attendre le chargement
              time.sleep(3)
              WebDriverWait(driver, 30).until(
                  EC.presence_of_element_located((By.TAG_NAME, "table"))
              )
              
              # Extraire avec BeautifulSoup
              soup = BeautifulSoup(driver.page_source, 'html.parser')
              
              # Trouver le tableau
              table = soup.find('table')
              if not table:
                  self.stdout.write("⚠️ Tableau non trouvé, arrêt.")
                  break
              
              rows = table.find_all('tr')
              if len(rows) <= 1:
                  self.stdout.write("⚠️ Aucune donnée, arrêt.")
                  break
              
              page_offers = 0
              
              for row in rows[1:]:
                  cells = row.find_all('td')
                  if len(cells) < 5:
                      continue
                  
                  try:
                      titre = self.clean_text(cells[0].text) if len(cells) > 0 else ""
                      
                      if not titre or len(titre) < 5:
                          continue
                      
                      # Filtres
                      if not self.matches_keywords(titre):
                          continue
                      if self.matches_exclude(titre):
                          continue
                      
                      pays = self.clean_text(cells[1].text) if len(cells) > 1 else ""
                      projet = self.clean_text(cells[2].text) if len(cells) > 2 else ""
                      avis_type = self.clean_text(cells[3].text) if len(cells) > 3 else ""
                      langue = self.clean_text(cells[4].text) if len(cells) > 4 else ""
                      
                      # ✅ FORMATER LA DATE
                      date_pub_raw = self.clean_text(cells[5].text) if len(cells) > 5 else "N/A"
                      date_pub = self._format_date_banque_mondiale(date_pub_raw)
                      
                      lien_site = "N/A"
                      link_elem = cells[0].find('a', href=True) if len(cells) > 0 else None
                      if link_elem:
                          lien_site = link_elem.get('href')
                          if lien_site and not lien_site.startswith('http'):
                              lien_site = f"https://projects.banquemondiale.org{lien_site}"
                      
                      worksheet.append([
                          titre,
                          date_pub,
                          "Banque Mondiale",
                          avis_type if avis_type else self._detect_type_from_title(titre),
                          "N/A",
                          "N/A",
                          lien_site
                      ])
                      
                      page_offers += 1
                      total_offers += 1
                      self.scraped_count += 1
                      self.stdout.write(f"✅ Offre {self.scraped_count}: {titre[:50]}...")
                      
                  except Exception as e:
                      self.stdout.write(f"⚠️ Erreur ligne: {e}")
                      continue
              
              self.stdout.write(f"📊 Page {page}: {page_offers} offres trouvées")
            
            # ✅ PAGINATION - RECHERCHE DU LIEN VERS LA PAGE SUIVANTE
              next_button = None
              next_page_num = page + 1
  
              # Méthode 1: Chercher un lien avec le numéro de page suivant
              try:
                  next_button = driver.find_element(By.XPATH, f"//a[contains(text(), '{next_page_num}')]")
                  self.stdout.write(f"🔍 Page {next_page_num} trouvée par numéro")
              except:
                  pass
  
              # Méthode 2: Chercher le bouton "Suivant" ou ">"
              if not next_button:
                  try:
                      next_button = driver.find_element(By.XPATH, "//a[contains(text(), 'Suivant') or contains(text(), 'Next') or contains(text(), '>') or contains(text(), '»')]")
                      self.stdout.write("🔍 Bouton 'Suivant' trouvé")
                  except:
                      pass
  
              # Méthode 3: Chercher dans la pagination avec BeautifulSoup
              if not next_button:
                  soup_check = BeautifulSoup(driver.page_source, 'html.parser')
                  
                  # Chercher tous les liens dans la pagination
                  pagination_links = soup_check.find_all('a')
                  
                  # D'abord, chercher un nombre > page actuelle
                  for link in pagination_links:
                      link_text = link.text.strip()
                      if link_text.isdigit() and int(link_text) > page:
                          # Prendre le plus petit numéro > page actuelle (c'est la page suivante)
                          if not next_button or int(link_text) < int(next_button.text.strip()):
                              next_button = link
                              break
                  
                  # Si pas trouvé, chercher "Suivant" ou ">"
                  if not next_button:
                      for link in pagination_links:
                          if link.text.strip() in ['Suivant', 'Next', '>', '»']:
                              next_button = link
                              break
                  
                  if next_button:
                      self.stdout.write("🔍 Page suivante trouvée par BeautifulSoup")
  
              # ✅ CLIC AVEC ACTIONCHAINS
              if next_button:
                  try:
                      self.stdout.write(f"📄 Clic sur la page {page + 1}...")
                      
                      # Scroll
                      driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_button)
                      time.sleep(1)
                      
                      # Clic avec ActionChains
                      actions = ActionChains(driver)
                      actions.move_to_element(next_button).click().perform()
                      
                      page += 1
                      time.sleep(3)
                      continue
                  except Exception as e:
                      self.stdout.write(f"⚠️ Erreur clic sur page suivante: {e}")
                      break
              else:
                  # Vérifier si le bouton "Suivant" est désactivé (dernière page)
                  try:
                      disabled_next = driver.find_element(By.XPATH, "//span[contains(text(), 'Suivant') or contains(text(), 'Next') or contains(text(), '>')]")
                      if disabled_next:
                          self.stdout.write("ℹ️ Bouton 'Suivant' désactivé, fin de la pagination.")
                          break
                  except:
                      pass
                  
                  self.stdout.write("ℹ️ Aucun bouton de page suivante trouvé, fin de la pagination.")
                  break
          
          # Sauvegarde finale
          workbook.save(OUTPUT_FILE)
          self.stdout.write(self.style.SUCCESS(
              f"\n🎉 Scraping Banque Mondiale terminé!\n"
              f"📊 Total offres: {total_offers}\n"
              f"📁 Fichier: {OUTPUT_FILE}"
          ))
          
      except Exception as e:
          self.stdout.write(self.style.ERROR(f"❌ Erreur Banque Mondiale: {e}"))
          traceback.print_exc()
      finally:
          if workbook:
              try:
                  workbook.save(OUTPUT_FILE)
              except Exception as e:
                  self.stdout.write(self.style.ERROR(f"❌ Erreur sauvegarde: {e}"))
          self.cleanup_driver(driver)
  
    def _format_date_banque_mondiale(self, date_str):
      """
      Convertit une date du format '28 juillet 2026' ou 'Jul 28, 2026' en '28/07/2026'
      """
      if not date_str or date_str == "N/A" or len(date_str) < 5:
          return "N/A"
      try:
          # Mois en français
          months_fr = {
              'janvier': '01', 'février': '02', 'mars': '03', 'avril': '04',
              'mai': '05', 'juin': '06', 'juillet': '07', 'août': '08',
              'septembre': '09', 'octobre': '10', 'novembre': '11', 'décembre': '12'
          }
        
        # Mois en anglais
          months_en = {
              'January': '01', 'February': '02', 'March': '03', 'April': '04',
              'May': '05', 'June': '06', 'July': '07', 'August': '08',
              'September': '09', 'October': '10', 'November': '11', 'December': '12'
          }
        
          date_clean = date_str.lower().strip()
        
        # Format français: "28 juillet 2026"
          for month, num in months_fr.items():
              if month in date_clean:
                  date_clean = date_clean.replace(month, num)
                  parts = date_clean.split()
                  if len(parts) == 3:
                      jour = parts[0].zfill(2)
                      mois = parts[1]
                      annee = parts[2]
                      return f"{jour}/{mois}/{annee}"
        
        # Format anglais: "Jul 28, 2026"
          for month, num in months_en.items():
              if month.lower() in date_clean:
                  date_clean = date_clean.replace(month, num)
                  date_clean = date_clean.replace(',', '').strip()
                  parts = date_clean.split()
                  if len(parts) == 3:
                      # Vérifier l'ordre: "Jul 28 2026" ou "28 Jul 2026"
                      if parts[0].isdigit():
                          jour = parts[0].zfill(2)
                          mois = parts[1]
                          annee = parts[2]
                      else:
                          jour = parts[1].zfill(2)
                          mois = parts[0]
                          annee = parts[2]
                      return f"{jour}/{mois}/{annee}"
        
          return date_str
        
      except Exception as e:
          self.stdout.write(f"⚠️ Erreur formatage date '{date_str}': {e}")
          return date_str
      
    def scrape_enabel(self):
      """Scraping pour Enabel (Agence Belge de Développement)"""
      self.stdout.write("\n🔍 Démarrage du scraping Enabel...")
    
      OUTPUT_FILE = Path.cwd() / 'scraped_data' / 'enabel.xlsx'
      OUTPUT_FILE.parent.mkdir(exist_ok=True)
  
      driver = None
      workbook = None
      worksheet = None
      total_offers = 0
      page = 1
      
      try:
          driver = self.setup_chrome_driver()
          
          workbook = Workbook()
          worksheet = workbook.active
          worksheet.title = "Appels d'offres Enabel"
          
          # En-têtes
          headers = [
              "titre", 
              "date_de_publication", 
              "client", 
              "type_d_appel_d_offre",
              "date_limite", 
              "documents", 
              "lien_site"
          ]
          
          for col, header in enumerate(headers, 1):
              cell = worksheet.cell(row=1, column=col, value=header)
              cell.font = Font(bold=True, color="FFFFFF")
              cell.fill = PatternFill(start_color="1a5276", end_color="1a5276", fill_type="solid")
              cell.alignment = Alignment(horizontal="center", vertical="center")
          
          # ✅ BOUCLE SUR TOUTES LES PAGES
          while True:
              # URL avec pagination (à adapter selon la vraie structure d'Enabel)
              if page == 1:
                  url = "https://www.enabel.be/public-procurement/?in_category%5B%5D=all&in_country=1311&is_status=all#news"
              else:
                  # Essayer avec /page/N/
                  url = f"https://www.enabel.be/public-procurement/page/{page}/?in_category%5B%5D=all&in_country=1311&is_status=all"
              
              self.stdout.write(f"🌐 Accès à la page {page}...")
              driver.get(url)
              
              time.sleep(5)
              WebDriverWait(driver, 30).until(
                  EC.presence_of_element_located((By.CSS_SELECTOR, "h2, h3, .country, .closing-date"))
              )
              
              # Cookies (une seule fois)
              if page == 1:
                  try:
                      cookie_btn = WebDriverWait(driver, 10).until(
                          EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Accepter') or contains(., 'Accept')]"))
                      )
                      cookie_btn.click()
                      self.stdout.write("✅ Cookies acceptés")
                      time.sleep(2)
                  except Exception:
                      self.stdout.write("⚠️ Pas de popup cookies trouvée")
            
              soup = BeautifulSoup(driver.page_source, 'html.parser')
            
              # ✅ RECHERCHE DES OFFRES
              offers = []
              
              # Méthode 1: "Country : Mauritania"
              country_spans = soup.find_all(string=re.compile(r'Country\s*:\s*Mauritania'))
              for span in country_spans:
                  parent = span.parent
                  while parent and parent.name != 'div':
                      parent = parent.parent
                  if parent and parent not in offers:
                      offers.append(parent)
              
              # Méthode 2: "Closing date"
              if not offers:
                  date_spans = soup.find_all(string=re.compile(r'Closing date\s*:'))
                  for span in date_spans:
                      parent = span.parent
                      while parent and parent.name != 'div':
                          parent = parent.parent
                      if parent and parent not in offers:
                          offers.append(parent)
              
              # Méthode 3: Titres longs
              if not offers:
                  for elem in soup.find_all(['h2', 'h3', 'p']):
                      text = elem.get_text(strip=True)
                      if len(text) > 50 and ('Marché' in text or 'public' in text or 'fourniture' in text or 'services' in text):
                          parent = elem.parent
                          while parent and parent.name != 'div':
                              parent = parent.parent
                          if parent and parent not in offers:
                              offers.append(parent)
              
              if not offers:
                  self.stdout.write(f"⚠️ Aucune offre sur la page {page}, arrêt.")
                  break
              
              page_offers = 0
              
              for offer in offers:
                  try:
                      # Titre
                      title_elem = None
                      for elem in offer.find_all(['h2', 'h3', 'p', 'div']):
                          text = elem.get_text(strip=True)
                          if len(text) > 30 and not text.startswith('Country') and not text.startswith('Closing'):
                              title_elem = elem
                              break
                      
                      titre = self.clean_text(title_elem.text) if title_elem else "Titre non trouvé"
                      
                      if not self.matches_keywords(titre):
                          continue
                      if self.matches_exclude(titre):
                          continue
                      
                      # Date
                      date_elem = offer.find(string=re.compile(r'Closing date\s*:'))
                      if date_elem:
                          date_limite_raw = self.clean_text(date_elem.split(':')[-1])
                          date_limite = self._format_date_enabel(date_limite_raw)
                      else:
                          date_limite = "N/A"
                      
                      worksheet.append([
                          titre,
                          "N/A",
                          "Enabel",
                          self._detect_type_from_title(titre),
                          date_limite,
                          "N/A",
                          "N/A"
                      ])
                      
                      page_offers += 1
                      total_offers += 1
                      self.scraped_count += 1
                      self.stdout.write(f"✅ Offre {self.scraped_count}: {titre[:50]}...")
                      
                  except Exception as e:
                      self.stdout.write(f"⚠️ Erreur: {e}")
                      continue
              
              self.stdout.write(f"📊 Page {page}: {page_offers} offres")
              
              # ✅ PAGINATION - 3 MÉTHODES (comme Banque Mondiale)
              next_button = None
  
              # Méthode 1: Chercher "Next", "Suivant", ">"
              try:
                  next_button = driver.find_element(By.XPATH, "//a[contains(text(), 'Next') or contains(text(), 'Suivant') or contains(text(), '>')]")
                  self.stdout.write("🔍 Bouton 'Suivant' trouvé")
              except:
                  pass
  
              # Méthode 2: Chercher le numéro de page suivant
              if not next_button:
                  try:
                      next_page_num = page + 1
                      next_button = driver.find_element(By.XPATH, f"//a[contains(text(), '{next_page_num}')]")
                      self.stdout.write(f"🔍 Page {next_page_num} trouvée")
                  except:
                      pass
  
              # Méthode 3: Chercher dans la pagination avec BeautifulSoup
              if not next_button:
                  soup_check = BeautifulSoup(driver.page_source, 'html.parser')
                  pagination_links = soup_check.find_all('a')
                  
                  # Chercher un nombre > page actuelle
                  for link in pagination_links:
                      link_text = link.text.strip()
                      if link_text.isdigit() and int(link_text) > page:
                          if not next_button or int(link_text) < int(next_button.text.strip()):
                              next_button = link
                              break
                  
                  # Si pas trouvé, chercher "Next" ou "Suivant"
                  if not next_button:
                      for link in pagination_links:
                          if link.text.strip() in ['Next', 'Suivant', '>', '»']:
                              next_button = link
                              break
                  
                  if next_button:
                      self.stdout.write("🔍 Page suivante trouvée par BeautifulSoup")
  
              # ✅ CLIC
              if next_button:
                  try:
                      self.stdout.write(f"📄 Clic sur la page suivante...")
                      driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_button)
                      time.sleep(1)
                      actions = ActionChains(driver)
                      actions.move_to_element(next_button).click().perform()
                      page += 1
                      time.sleep(3)
                      continue
                  except Exception as e:
                      self.stdout.write(f"⚠️ Erreur clic: {e}")
                      break
              else:
                  # Vérifier si désactivé
                  try:
                      disabled = driver.find_element(By.XPATH, "//span[contains(text(), 'Next') or contains(text(), 'Suivant')]")
                      if disabled:
                          self.stdout.write("ℹ️ Bouton 'Suivant' désactivé, fin.")
                          break
                  except:
                      pass
                  
                  self.stdout.write("ℹ️ Aucun bouton de page suivante, fin.")
                  break
          
          workbook.save(OUTPUT_FILE)
          self.stdout.write(self.style.SUCCESS(
              f"\n🎉 Scraping Enabel terminé!\n"
              f"📊 Total offres: {total_offers}\n"
              f"📁 Fichier: {OUTPUT_FILE}"
          ))
          
      except Exception as e:
          self.stdout.write(self.style.ERROR(f"❌ Erreur Enabel: {e}"))
          traceback.print_exc()
      finally:
          if workbook:
              try:
                  workbook.save(OUTPUT_FILE)
              except Exception as e:
                  self.stdout.write(self.style.ERROR(f"❌ Erreur sauvegarde: {e}"))
          self.cleanup_driver(driver)
  
    def _format_date_enabel(self, date_str):
      """Convertit '27 July 2026 10:00' en '27/07/2026'"""
      if not date_str or date_str == "N/A":
          return "N/A"
      try:
          months = {
              'January': '01', 'February': '02', 'March': '03', 'April': '04',
              'May': '05', 'June': '06', 'July': '07', 'August': '08',
              'September': '09', 'October': '10', 'November': '11', 'December': '12'
          }
          date_clean = date_str.strip()
          parts = date_clean.split()
          if len(parts) >= 3:
              day = parts[0].zfill(2)
              month = months.get(parts[1], parts[1])
              year = parts[2]
              return f"{day}/{month}/{year}"
          return date_str
      except Exception:
          return date_str