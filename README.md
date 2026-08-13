# change remote URL

Change `gitlab.uliege.be` en `ssh.gitlab.uliege.be` dans tous les repositories d'un répertoire.

Exemple:
```
python3 change_gitlab_remote.py --dry-run d:\dev 
```
inspecter la sortie (exemple)
```
Resume
  Depots trouves                 : 101
  Fichiers config modifies       : 63
  URLs modifiees                 : 64
  Fichiers config sans changement: 37
  Fichiers config inaccessibles  : 1
Dry-run termine : aucun fichier n'a ete modifie.
```
ensuite:
```
python3 change_gitlab_remote.py d:\dev
```
