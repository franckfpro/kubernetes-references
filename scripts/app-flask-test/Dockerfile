# Utiliser une image officielle Python légère
FROM python:3.11-slim

# Définir le dossier de travail à l'intérieur du conteneur
WORKDIR /app

# Copier le fichier des dépendances et les installer
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copier le reste du code source dans le conteneur
COPY . .

# Indiquer le port sur lequel l'application écoute
EXPOSE 5000

# Définir la commande pour lancer l'application
CMD ["python", "app.py"]