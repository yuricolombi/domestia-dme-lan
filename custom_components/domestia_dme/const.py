"""Constantes pour l'intégration Domestia DME-LAN."""

DOMAIN = "domestia_dme"
PLATFORMS = ["light", "switch"]
SIGNAL_STATE_UPDATED = f"{DOMAIN}_state_updated"

CONF_CONTROLLER = "controller"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_POLL_INTERVAL = "poll_interval"

DEFAULT_PORT = 52001
# Un sondage ATRRELAIS dure ~27 ms ; 0,3 s détecte un appui de bouton en
# moins d'une demi-seconde pour ~10 % de la capacité du contrôleur.
DEFAULT_POLL_INTERVAL = 0.3
MIN_POLL_INTERVAL = 0.1
DEFAULT_CONFIG_FILE = "config.json"

CMD_ATTRL = 13        # 0x0D - Toggle sortie / groupe
CMD_ATRLON = 14       # 0x0E - Active sortie / groupe (dimmer : dernière valeur)
CMD_ATRLOFF = 15      # 0x0F - Désactive sortie / groupe
CMD_ATCDIM = 16       # 0x10 - Commande dimmer (valeur 0..64, sorties 13..192)
CMD_ATRRELAIS = 60    # 0x3C - Lecture état des sorties (0..64)
CMD_ATWRELAIS = 150   # 0x96 - Écriture de plusieurs sorties (non utilisée ici)

DOMESTIA_MAX_DIM = 64
MAX_OUTPUT_ID = 192
MIN_DIMMER_ID = 13
DIMMABLE_PROFILES = ("standard", "hysteresis")
PROFILES = ("non_dimmable", *DIMMABLE_PROFILES)
ENTITY_TYPES = ("light", "switch", "virtual")

# Réponse ATRRELAIS validée sur matériel : FF 00 C0 + 192 valeurs, sans CRC.
ATRRELAIS_HEADER = bytes([0xFF, 0x00, 0xC0])
ATRRELAIS_REPLY_LEN = 195

CONNECT_TIMEOUT = 3.0
REPLY_TIMEOUT = 3.0
RETRY_DELAY = 2.0  # pause entre deux tentatives quand le contrôleur est injoignable
