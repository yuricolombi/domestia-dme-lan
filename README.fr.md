# Domestia DME-LAN

Intégration personnalisée Home Assistant pour les contrôleurs **Domestia DME-LAN** en
TCP local (port `52001`). Elle s’appuie sur la documentation publique (limitée) fournie
par Domestia (🙏 à eux) ainsi que sur des mesures effectuées sur une installation réelle.
Elle gère uniquement les **éclairages** (lampes y compris les variateurs) et les **prises**,
ainsi que les **sorties virtuelles** utilisées pour détecter quels interrupteurs muraux ont été utilisés.
Les volets, thermostats et sorties RVB ne sont pas pris en charge.

## Version du firmware

Cette intégration a été développée et testée avec la version 4.20 du firmware DME-LAN.
Les autres versions n’ont pas été testées.

## Fonctionnalités

- TCP local, sans cloud. Une **connexion persistante unique** est utilisée (le
  contrôleur accepte environ 3 connexions simultanées, partagées avec Home Manager et
  l’application Domestia) et tous les accès sont sérialisés.
- Interrogation de l’état (polling) avec `ATRRELAIS` (`0x3C`), toutes les
  `poll_interval` secondes (`0.3` par défaut). Une interrogation prend environ 30 ms.
  L’état affiché dans Home Assistant est toujours celui relu depuis le contrôleur après
  chaque commande.
- Entités `light` (variateur et tout-ou-rien), `switch` et `virtual`.
- Les entités deviennent `unavailable` lorsque le contrôleur est inaccessible et se
  rétablissent automatiquement.
- Entrée d’intégration standard : rechargement sans redémarrage, un appareil par
  sortie.
- Les commandes sont vérifiées : le contrôleur répond `OK` ou `NOK` ; un `NOK` est
  signalé comme une erreur dans Home Assistant au lieu d’être ignoré.

## Installation

### 1. Installer l’intégration

**Avec HACS / le Marketplace (recommandé)**

1. Dans Home Assistant, ouvrez **Paramètres > Marketplace** (ou **HACS** pour les versions
   antérieures à Home Assistant 2026.11).
2. Recherchez **Domestia DME-LAN** et installez-la.
3. Redémarrez Home Assistant.

**Manuellement**

Copiez `custom_components/domestia_dme` dans `<config>/custom_components/`, puis
redémarrez Home Assistant.

### 2. Créer le fichier de configuration

Une installation via la Marketplace copie uniquement le dossier `custom_components/domestia_dme`
sur votre système ; le fichier de configuration d’exemple n’est donc pas copié.
Téléchargez-le depuis le dépôt :
[`domestia_dme.example.json`](https://github.com/yuricolombi/domestia-dme-lan/blob/main/domestia_dme.example.json)
(utilisez le bouton **Raw** ou **Download**), enregistrez-le sous
`<config>/domestia_dme.json`, puis modifiez-le (voir ci-dessous). Utilisez Domestia
Home Manager pour vérifier les numéros de sorties.

Si vous avez effectué une installation manuelle à partir d’un clone du dépôt, copiez
simplement `domestia_dme.example.json` vers `<config>/domestia_dme.json`.

### 3. Créer l’entrée d’intégration

Redémarrez Home Assistant si vous avez modifié des fichiers, puis créez l’intégration
de l’une des deux façons suivantes :

- ajoutez cette ligne dans `configuration.yaml` et redémarrez de nouveau : l’entrée
  d’intégration est alors créée automatiquement (la ligne peut ensuite être retirée) ;
- ou allez dans **Paramètres > Appareils et services > Ajouter une intégration >
  Domestia DME-LAN**.

```yaml
domestia_dme:
