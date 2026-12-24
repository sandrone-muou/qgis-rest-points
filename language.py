from qgis.core import QgsSettings


KEY = 'plugins/qgis-rest-points/language'
chinese = QgsSettings().value(KEY, 'en') == 'zh'


def set_language(code):
    global chinese
    chinese = code == 'zh'
    QgsSettings().setValue(KEY, code)


def text(english, chinese_text):
    return chinese_text if chinese else english
