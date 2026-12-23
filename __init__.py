def classFactory(iface):
    from .plugin import RestPointDistancePlugin
    return RestPointDistancePlugin(iface)
