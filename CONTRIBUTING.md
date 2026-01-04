# Contributing to AI/DC Trading System

Merci de votre intérêt pour contribuer à ce projet ! 🎉

## 🚀 Quick Start

1. **Fork** le repository
2. **Clone** votre fork : `git clone https://github.com/YOUR_USERNAME/System_sans_30_tickers.git`
3. **Créez une branche** : `git checkout -b feature/ma-nouvelle-feature`
4. **Installez les dépendances** : `pip install -r requirements.txt`
5. **Faites vos changements**
6. **Testez** : `pytest tests/ -v`
7. **Commit** : `git commit -m "feat: description de la feature"`
8. **Push** : `git push origin feature/ma-nouvelle-feature`
9. **Créez une Pull Request**

## 📋 Guidelines

### Style de Code

- Suivez PEP 8 (vérifiable avec `ruff check .`)
- Utilisez des type hints Python 3.10+
- Documentez les fonctions avec docstrings

### Commits

Utilisez le format [Conventional Commits](https://www.conventionalcommits.org/) :

- `feat:` nouvelle fonctionnalité
- `fix:` correction de bug
- `docs:` documentation seulement
- `style:` formatage (pas de changement de logique)
- `refactor:` refactoring (pas de nouvelle feature ni fix)
- `test:` ajout/modification de tests
- `chore:` tâches de maintenance

### Tests

- Ajoutez des tests pour toute nouvelle fonctionnalité
- Les tests doivent passer avant de soumettre une PR
- Visez >80% de couverture pour le nouveau code

### Documentation

- Mettez à jour le README si vous changez l'API
- Documentez les nouvelles fonctionnalités

## 🐛 Signaler un Bug

1. Vérifiez que le bug n'est pas déjà signalé
2. Créez une issue avec :
   - Description claire du problème
   - Étapes pour reproduire
   - Comportement attendu vs observé
   - Environnement (OS, Python version)

## 💡 Proposer une Feature

1. Ouvrez une issue "Feature Request"
2. Décrivez le use case
3. Discutez avec les maintaineurs avant d'implémenter

## 📞 Contact

Pour toute question, ouvrez une issue GitHub.
