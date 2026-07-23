Commande utiles a savoir:

#==================================================================================================#

Commande avec les deux filtres :

bash

python manage.py scraping --site=all --keywords="informatique,reseau,securite,digital,systeme" --exclude-keywords="materiaux,construction,plomberie,peinture,ciment,fer,bois"

#==================================================================================================#

Scraper ET importer en une seule commande

bash

python manage.py scraping --site=all --keywords="informatique,reseau,securite" --import-to-db

#==================================================================================================#

Scraper sans importer (comportement par défaut)

bash

python manage.py scraping --site=all --keywords="informatique,reseau,securite"

#==================================================================================================#

Importer seulement les fichiers existants (sans scraper)

bash

python manage.py import_scraped_data --drop
#==================================================================================================#