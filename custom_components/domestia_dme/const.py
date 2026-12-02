"""Constantes pour l'intégration Domestia DME-LAN."""

DOMAIN = "domestia_dme"
PLATFORMS = ["light", "switch"]

CONF_CONTROLLER = "controller"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_POLL_INTERVAL = "poll_interval"

DEFAULT_HOST = "192.168.1.210"
DEFAULT_PORT = 52001
DEFAULT_POLL_INTERVAL = 1.0
DEFAULT_CONFIG_FILE = "config.json"

CMD_ATTRL = 13        # 0x0D - Toggle sortie / groupe
CMD_ATRLON = 14       # 0x0E - Active sortie / groupe
CMD_ATRLOFF = 15      # 0x0F - Désactive sortie / groupe
CMD_ATCDIM = 16       # 0x10 - Commande dimmer (valeur 0..64)
CMD_ATRRELAIS = 60    # 0x3C - Lecture état des sorties (0..64)

DOMESTIA_MAX_DIM = 64
