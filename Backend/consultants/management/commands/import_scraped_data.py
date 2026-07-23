import os
import pandas as pd
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import transaction
from consultants.models import AppelOffre
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Importe les données des fichiers Excel dans la base de données'

    def add_arguments(self, parser):
        parser.add_argument(
            '--drop',
            action='store_true',
            help='Supprime toutes les données existantes avant l\'import',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Simule l\'import sans modifier la base de données',
        )

    def handle(self, *args, **options):
        drop_existing = options.get('drop', False)
        dry_run = options.get('dry_run', False)

        self.stdout.write("=" * 60)
        self.stdout.write("📂 IMPORT DES DONNÉES SCRAPPÉES")
        self.stdout.write("=" * 60)

        scraped_dir = Path.cwd() / 'scraped_data'
        
        if not scraped_dir.exists():
            self.stdout.write(self.style.ERROR(f"❌ Dossier {scraped_dir} non trouvé"))
            return

        excel_files = list(scraped_dir.glob('*.xlsx'))
        
        if not excel_files:
            self.stdout.write(self.style.WARNING("⚠️ Aucun fichier Excel trouvé dans scraped_data"))
            return

        self.stdout.write(f"📁 {len(excel_files)} fichier(s) trouvé(s):")
        for f in excel_files:
            self.stdout.write(f"   - {f.name}")

        if drop_existing:
            if dry_run:
                self.stdout.write(self.style.WARNING("🔍 [DRY-RUN] Les données existantes NE SERONT PAS supprimées"))
            else:
                self.stdout.write(self.style.WARNING("⚠️ SUPPRESSION DE TOUTES LES DONNÉES EXISTANTES..."))
                #✅ SUPPRIME LA CONFIRMATION - Suppression automatique
                count = AppelOffre.objects.all().delete()
                self.stdout.write(f"🗑️ {count[0]} enregistrements supprimés")

        total_imported = 0
        total_errors = 0
        file_stats = []

        for file_path in excel_files:
            self.stdout.write(f"\n📄 Traitement de: {file_path.name}")
            
            try:
                # ✅ Lire le fichier Excel avec gestion d'encodage
                df = pd.read_excel(file_path, engine='openpyxl')
                
                # ✅ Convertir TOUTES les colonnes texte en UTF-8 proprement
                for col in df.select_dtypes(include=['object']).columns:
                    df[col] = df[col].astype(str).str.encode('utf-8', errors='ignore').str.decode('utf-8')
                    df[col] = df[col].replace('nan', '').replace('None', '')
                
                self.stdout.write(f"   {len(df)} lignes trouvées")

                imported_count = 0
                error_count = 0

                for index, row in df.iterrows():
                    try:
                        titre = str(row.get('titre', '') or row.get('Titre', ''))
                        if not titre or titre == 'nan' or titre == '':
                            continue

                        if dry_run:
                            imported_count += 1
                            continue

                        # ✅ Nettoyer chaque champ pour éviter les erreurs d'encodage
                        def clean_value(val):
                            if pd.isna(val):
                                return None
                            if isinstance(val, str):
                                val = val.strip()
                                if val == '' or val == 'nan' or val == 'None':
                                    return None
                                # ✅ Supprimer les caractères problématiques
                                val = val.encode('utf-8', errors='ignore').decode('utf-8')
                                return val
                            return val

                        appel_offre = AppelOffre(
                            titre=titre,
                            date_de_publication=self._parse_date(row.get('date_de_publication', row.get('Date de publication', None))),
                            date_limite=self._parse_date(row.get('date_limite', row.get('Date limite', None))),
                            client=clean_value(row.get('client', row.get('Client', ''))),
                            type_d_appel_d_offre=clean_value(row.get('type_d_appel_d_offre', row.get('Type', ''))),
                            description=clean_value(row.get('description', row.get('Description', ''))),
                            critere_evaluation=clean_value(row.get('critere_evaluation', row.get('Critères', ''))),
                            documents=clean_value(row.get('documents', row.get('Documents', ''))),
                            lien_site=clean_value(row.get('lien_site', row.get('Lien', ''))),
                        )
                        appel_offre.save()
                        imported_count += 1

                    except Exception as e:
                        error_count += 1
                        self.stdout.write(self.style.WARNING(f"   ⚠️ Erreur ligne {index + 2}: {str(e)[:100]}"))

                total_imported += imported_count
                total_errors += error_count

                file_stats.append({
                    'file': file_path.name,
                    'rows': len(df),
                    'imported': imported_count,
                    'errors': error_count
                })

                self.stdout.write(self.style.SUCCESS(f"   ✅ {imported_count} offres importées de {file_path.name}"))

            except Exception as e:
                self.stdout.write(self.style.ERROR(f"   ❌ Erreur lors de la lecture de {file_path.name}: {e}"))
                total_errors += 1

        self.stdout.write("\n" + "=" * 60)
        self.stdout.write("📊 RÉSULTATS DE L'IMPORTATION")
        self.stdout.write("=" * 60)

        for stat in file_stats:
            self.stdout.write(f"   📄 {stat['file']}: {stat['imported']} importées / {stat['errors']} erreurs")

        self.stdout.write(f"\n   ✅ Total importées: {total_imported}")
        self.stdout.write(f"   ⚠️ Total erreurs: {total_errors}")

        if dry_run:
            self.stdout.write(self.style.WARNING("\n🔍 [DRY-RUN] Aucune donnée n'a été modifiée"))

        self.stdout.write(self.style.SUCCESS(f"\n✅ Importation terminée!"))

    def _parse_date(self, value):
        """Parse une date depuis différents formats"""
        if pd.isna(value) or not value:
            return None
        try:
            if isinstance(value, pd.Timestamp):
                return value.date()
            if isinstance(value, str):
                from datetime import datetime
                value = value.strip()
                for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y']:
                    try:
                        return datetime.strptime(value, fmt).date()
                    except ValueError:
                        continue
            return None
        except:
            return None