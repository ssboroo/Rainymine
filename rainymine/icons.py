"""Consistent native vector icons. No downloads or external icon fonts."""
from functools import lru_cache
from PySide6.QtCore import QByteArray,Qt
from PySide6.QtGui import QIcon,QPixmap,QPainter
from PySide6.QtSvg import QSvgRenderer

PATHS={
 'file':'<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6"/>',
 'folder':'<path d="M3 7V5h6l2 2h10v13H3zM3 10h18"/>',
 'save':'<path d="M4 3h14l3 3v15H3V3zM7 3v6h10V3M7 21v-8h10v8M14 5v2"/>',
 'plus':'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M12 7v10M7 12h10"/>',
 'upload':'<path d="M12 16V3m-4 4 4-4 4 4M4 15v6h16v-6"/>',
 'download':'<path d="M12 3v13m-4-4 4 4 4-4M4 16v5h16v-5"/>',
 'holes':'<circle cx="5" cy="4" r="2"/><circle cx="13" cy="4" r="2"/><path d="M5 6v4l7 11M13 6v6l6 9M19 3v9"/>',
 'grid':'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
 'cube':'<path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5v10"/>',
 'surface':'<path d="m2 18 6-11 6 5 4-8 4 14-10 4zM2 18l12-6 8 6M8 7l4 15M18 4l-4 8"/>',
 'chart':'<path d="M4 3v17h17M7 15l4-5 4 3 5-8"/><circle cx="11" cy="10" r="1"/><circle cx="15" cy="13" r="1"/>',
 'pick':'<circle cx="12" cy="12" r="7"/><path d="M12 1v6M12 17v6M1 12h6M17 12h6"/>',
 'polygon':'<path d="m4 6 11-3 6 11-8 7-11-6z"/><circle cx="4" cy="6" r="1.5"/><circle cx="15" cy="3" r="1.5"/><circle cx="21" cy="14" r="1.5"/>',
 'undo':'<path d="m8 5-5 5 5 5M3 10h11a6 6 0 0 1 0 12"/>',
 'redo':'<path d="m16 5 5 5-5 5M21 10H10a6 6 0 0 0 0 12"/>',
 'pit':'<path d="M2 5h5v5h5v5h5v5h5M2 10h2v5h5v5h5"/>',
 'gear':'<path d="M3 6h18M3 12h18M3 18h18"/><circle cx="8" cy="6" r="2" fill="white"/><circle cx="16" cy="12" r="2" fill="white"/><circle cx="10" cy="18" r="2" fill="white"/>',
 'search':'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',
 'split':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
 'help':'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 4 3c-1 .4-1 1-1 2M12 17h.01"/>',
 'label':'<path d="M3 4h8l10 10-7 7L3 10z"/><circle cx="7" cy="8" r="1"/>',
 'expand':'<path d="M8 3H3v5M16 3h5v5M21 16v5h-5M3 16v5h5"/>',
 'chevron':'<path d="m8 9 4 4 4-4"/>',
}

PATHS.update({
    'device':'<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4M7 21h10M7 10l3 3 6-6"/>',
 'layers':'<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
 'section':'<path d="M7 2 3 22h15l4-20zM3 14l19-7M14 1l-3 22"/>',
 'measure':'<path d="m3 18 15-15 4 4-15 15zM8 13l3 3M12 9l3 3M16 5l3 3"/>',
 'pan':'<path d="M8 13V5a2 2 0 0 1 4 0v7V3a2 2 0 0 1 4 0v9-6a2 2 0 0 1 4 0v10c0 5-4 7-8 7-3 0-4-2-6-5l-4-6q1-3 4-1l2 3"/>',
 'rotate':'<path d="M21 8A9 9 0 1 0 21 17M21 2v7h-7"/>',
 'zoom':'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6M7 10h6M10 7v6"/>'
})
@lru_cache(maxsize=320)
def icon(kind, color='#142a43'):
    # Render native-resolution artwork for the common Qt device pixel ratios.
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<g fill="none" stroke="{color}" stroke-width="1.75" stroke-linecap="round" '
           f'stroke-linejoin="round">{PATHS.get(kind, PATHS["gear"])}</g></svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for side in (16, 20, 22, 24, 28, 32, 40, 48, 64, 96):
        pix = QPixmap(side, side)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        renderer.render(painter)
        painter.end()
        result.addPixmap(pix)
    return result


def brand_icon():
    from pathlib import Path
    import sys
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    return QIcon(str(root / 'assets' / 'rainymine-brand.svg'))
# Local 24-unit artwork kept independent of system icon themes.
PATHS.update({
    'stockpile':'<path d="M2 20h20L14 8l-4 6-2-3zM3 5h8l2 3M5 8h.1M9 8h.1"/>',
    'fold':'<path d="M2 10C8-8 13 22 22 4M2 15C8-3 13 27 22 9M2 20C8 2 13 32 22 14"/>',
    'database':'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0"/>',
    'sample':'<path d="M7 3h10M9 3v11l-4 5q-1 2 2 2h10q3 0 2-2l-4-5V3M9 14h6"/><circle cx="12" cy="10" r=".7"/>',
    'shield':'<path d="m12 2 8 3v6q0 7-8 11-8-4-8-11V5zM8 12l3 3 5-6"/>',
    'check':'<rect x="4" y="4" width="16" height="17" rx="2"/><path d="m8 13 3 3 5-6M9 2h6v4H9z" fill="white"/>',
    'edit':'<path d="M4 16 17 3l4 4L8 20l-5 1zM14 6l4 4M13 20h8"/>',
    'route':'<circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 5h10a3.5 3.5 0 0 1 0 7H7a3.5 3.5 0 0 0 0 7h10"/>',
    'tunnel':'<path d="M2 21v-9a10 10 0 0 1 20 0v9H2zm4 0v-9a6 6 0 0 1 12 0v9M12 2v4M4 6l3 3M20 6l-3 3"/>',
    'fault':'<path d="m13 2-5 11h7l-4 9M3 6h5M2 10h4M18 12h4M16 17h5"/>',
    'bars':'<path d="M3 3v18h19M7 16v-5h3v5zM13 16V5h3v11zM19 16V9h2v7z"/>',
    'schedule':'<rect x="2" y="4" width="20" height="17" rx="2"/><path d="M2 9h20M7 2v4M17 2v4M6 13h5M11 17h7"/>',
    'balance':'<path d="M12 2v19M7 21h10M3 6h18M6 6l-4 9h8zM18 6l-4 9h8z"/>',
    'report':'<path d="M4 2h11l5 5v15H4zM15 2v6h5M8 17v-3M12 17V9M16 17v-6"/>',
    'printer':'<path d="M6 8V3h12v5M6 17H2V8h20v9h-4M6 14h12v7H6zM17 11h2"/>',
    'camera':'<path d="M3 6h5l2-3h5l2 3h4v14H3z"/><circle cx="12" cy="13" r="4"/>',
    'map':'<path d="M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3zM9 2v17M15 5v17"/>',
    'eye':'<path d="M2 12Q12-3 22 12 12 27 2 12z"/><circle cx="12" cy="12" r="4"/>',
    'compass':'<circle cx="12" cy="12" r="10"/><path d="m16 6-2 8-6 4 2-8zM10 10l4 4"/>',
    'ellipse':'<ellipse cx="12" cy="12" rx="11" ry="6" transform="rotate(-35 12 12)"/><path d="M12 3v18M3 12h18"/>',
    'assistant':'<rect x="3" y="7" width="18" height="14" rx="4"/><path d="M12 7V3M8 12v2M16 12v2M10 17h4M1 12v4M23 12v4"/><circle cx="12" cy="2" r="1"/>',
    'play':'<circle cx="12" cy="12" r="10"/><path d="m10 7 7 5-7 5z"/>',
    'record':'<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="5" fill="#af4935"/>',
    'workflow':'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><path d="M10 6h7v8M3 17h7m-3-3 3 3-3 3"/>',
    'left':'<path d="M20 12H4m7-7-7 7 7 7"/>',
    'right':'<path d="M4 12h16m-7-7 7 7-7 7"/>',
    'filter':'<path d="M2 4h20l-8 9v6l-4 2v-8z"/>',
    'truck':'<path d="M2 4h13v13H2zM15 9h4l3 5v3h-7z"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/>',
    'star':'<path d="m12 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z"/>',
    'palette':'<path d="M12 2a10 10 0 1 0 0 20q4 0 2-4t3-4q6 0 4-6-2-6-9-6z"/><circle cx="7" cy="11" r="1"/><circle cx="11" cy="7" r="1"/><circle cx="16" cy="8" r="1"/>',
})
PATHS['import'] = PATHS['download']
PATHS['export'] = PATHS['upload']

TAB_ICONS = ('folder','holes','layers','cube','pit','eye','chart','compass','printer','workflow')
TAB_COLORS = ('#165586','#146960','#087266','#4853a4','#9a5020','#125779','#664497','#9a5020','#344f70','#066f77')
COMMAND_ICONS = {
    'Төхөөрөмж шалгах':'device',
    'Жишээ ажиллуулах':'play',
    'Шинэ':'plus','Нээх':'folder','Хадгалах':'save','Оруулах':'import','Гаргах':'export',
    'Давхарга':'layers','Огтлол':'section','Хэмжих':'measure','Хайх':'search','Шилжүүлэх':'pan',
    'Эргүүлэх':'rotate','Томруулах':'zoom','Сонгох':'pick','Тохиргоо':'gear',
    'Амсар':'pick','Замнал':'holes','Сорьц':'sample','Литологи':'layers','Сорьцын бүрхэлт':'bars',
    'Хяналтын сорьц':'shield','Шалгах':'check','Композит':'grid','Замнал CSV':'route',
    'Өгөгдлийн сан унших':'database','Шугам / Олон өнцөгт':'polygon','Геометр засах':'edit',
    'Гадарга XYZ':'surface','Тасралтын шугам':'fault','Тор шалгах':'check','RBF хүдрийн гадарга':'surface',
    'Өрөмдлөгөөс давхарга үүсгэх':'layers','Давхарга шинэчлэх':'rotate','Огтлол ба тайлан':'section',
    'Овоолгын хуваарь':'stockpile',
    'Агуулгын хяналт':'chart','Судал ба атираа':'fold',
    'Заагийн хяналт':'shield','Цооног төлөвлөх':'holes','Домэйнээр тонн тооцох':'balance',
    'Давхаргын биет үүсгэх':'cube','Давхаргыг дискэнд тооцох':'database','Блок загвар үүсгэх':'cube',
    'Домэйны хүрээ':'polygon','3 зүсэлт / Бүх блок':'split','Вариограмм тохируулах':'chart',
    'Хөндлөн шалгалт':'check','Гадаад харьцуулалт':'balance','Хагарлын хавтгай':'fault',
    'Нягт / Заагийн агуулга':'bars','ЭБМЗ багц гаргах':'report','Тайлангийн тохиргоо…':'gear',
    'Ил уурхайн мөргөцөг':'pit','Далд уурхайн Малталт':'tunnel','Хүчин чадлын хуваарь':'schedule',
    'Зам / Тээвэр':'truck','MILP Оновчлол':'chart','Төслийн тайлан':'report','Ил уурхайн оновчлол':'pit',
    'Хуваарийн тайлан':'balance','3D':'cube','Дээрээс':'map','Урдаас':'surface','Төвлөрүүлэх':'expand',
    'Хос харагдац':'split','Агуулга / Литологи':'palette','Зай хэмжих':'measure','PNG зураг':'camera',
    'VTP геометр':'surface','Заавар':'help','Давхаргын самбар':'layers','Огтлол хадгалах':'save',
    'Огтлол нээх':'folder','Өмнөх огтлол':'left','Дараах огтлол':'right','X / Y / Z зүсэлт':'section',
    'Хиймэл оюуны туслах':'assistant','Render тохиргоо':'gear','Камер хадгалах':'camera',
    'Камер сэргээх':'expand','3D clipping box':'cube','Render хэмжилт':'measure',
    'Top-cut шинжилгээ':'chart','Өндөр агуулгын зай':'measure','Cell declustering':'grid',
    'Хувьсах эллипсоид':'ellipse','Ангиллын санал':'layers','Өрөмдлөгийн тор':'holes',
    'Хүдэр / хоосон хил':'polygon','TIN Cut / Fill':'surface','Wulff / Schmidt':'compass',
    'План / зүсэлт PDF':'printer','Контакт / чиглүүлэгч':'edit','Блок шүүх / тооцох':'filter',
    'AI команд ажиллуулах':'assistant','AI үйлдлийн бүртгэл':'report','AI композитын хүснэгт':'grid',
    'QA/QC зөвлөх':'shield','Аргачлалын ноорог':'edit','Бичлэг эхлэх':'record',
    'Бичлэг хадгалах':'save','Re-run All':'play',
}


def command_kind(text):
    title = ' '.join(text.replace('&', '').split())
    if title in COMMAND_ICONS:
        return COMMAND_ICONS[title]
    name = title.casefold()
    for hints, kind in (
        (('экспорт','export'), 'export'), (('импорт','import'), 'import'),
        (('хадгалах','save'), 'save'), (('нээх','open'), 'folder'),
        (('сэргээх','redo'), 'redo'), (('буцаах','undo'), 'undo'),
        (('тохиргоо','settings'), 'gear'), (('шинэ төсөл','нэмэх'), 'plus'),
        (('засах','edit'), 'edit'), (('хуваарь','schedule'), 'schedule'),
        (('шалгах','шалгалт','qa/qc'), 'check'), (('заавар','help'), 'help'),
        (('хоёр viewport',), 'split'), (('хайх',), 'search'), (('хагарал',), 'fault'),
        (('ороох','замнал','route'), 'route'), (('цооног','өрөмдлөг'), 'holes'),
        (('блок','block'), 'cube'), (('тайлан','report'), 'report'), (('огтлол','section'), 'section'),
        (('өгөгдөл','database','сан '), 'database'), (('геологи','давхарг'), 'layers'),
        (('pit','уурхай'), 'pit'), (('харьцуула','үнэлгээ','grade'), 'chart'),
        (('гадарг','tin ','mesh'), 'surface'), (('лиценз','license'), 'shield'),
    ):
        if any(word in name for word in hints):
            return kind


def semantic_icon(text, fallback):
    kind = command_kind(text)
    return icon(kind) if kind else fallback
