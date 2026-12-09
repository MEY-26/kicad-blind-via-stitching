"""English/Turkish UI catalogue and per-user preferences.

Only interface text is translated; net names, layer names and numbers are not.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

MESSAGES = {
    'title': ('Blind Via Stitching', 'Kör Via Dikişi'),
    'language': ('Language', 'Dil'),
    'grp_via': ('Via', 'Via'),
    'grp_layers': ('Layer span', 'Katman aralığı'),
    'grp_pattern': ('Pattern', 'Yerleşim deseni'),
    'grp_area': ('Placement area', 'Yerleşim alanı'),
    'grp_rules': ('Clearances', 'Boşluklar'),
    'grp_options': ('Options', 'Seçenekler'),
    'net': ('Net', 'Net'),
    'diameter': ('Via diameter (mm)', 'Via çapı (mm)'),
    'drill': ('Drill (mm)', 'Delik (mm)'),
    'netclass_defaults': ('Netclass sizes', 'Netclass ölçüleri'),
    'netclass_tip': ('Load via diameter, drill and clearance from the net class of the selected net.',
                     'Seçili netin net sınıfından via çapı, delik ve boşluk değerlerini yükle.'),
    'start_layer': ('Start layer', 'Başlangıç katmanı'),
    'end_layer': ('End layer', 'Bitiş katmanı'),
    'micro': ('Microvia', 'Mikrovia'),
    'via_type': ('Via type', 'Via tipi'),
    'kind_through': ('Through', 'Delikli (through)'),
    'kind_blind': ('Blind', 'Kör (blind)'),
    'kind_buried': ('Buried', 'Gömülü (buried)'),
    'kind_micro': ('Micro', 'Mikro'),
    'pattern': ('Pattern', 'Desen'),
    'pat_square': ('Square grid', 'Kare ızgara'),
    'pat_staggered': ('Staggered rows', 'Kaydırmalı sıralar'),
    'pat_hexagonal': ('Hexagonal', 'Altıgen'),
    'pat_perimeter': ('Perimeter fence', 'Kenar çiti'),
    'pat_perimeter_grid': ('Perimeter fence + grid', 'Kenar çiti + ızgara'),
    'spacing_x': ('Spacing X / pitch (mm)', 'X aralığı / adım (mm)'),
    'spacing_y': ('Spacing Y / row gap (mm)', 'Y aralığı / sıra arası (mm)'),
    'fence_rows': ('Fence rows', 'Çit sırası'),
    'edge_offset': ('Inset from area edge (mm)', 'Alan kenarından içeri (mm)'),
    'area': ('Area', 'Alan'),
    'area_copper': ('Net copper overlap', 'Net bakır çakışması'),
    'area_selection': ('Selected shapes / zones', 'Seçili şekiller / zonlar'),
    'area_board': ('Whole board outline', 'Tüm kart sınırı'),
    'require': ('Net copper required on', 'Net bakırı gereken yer'),
    'req_ends': ('Start and end layers', 'Başlangıç ve bitiş katmanı'),
    'req_all': ('Every layer in the span', 'Aralıktaki her katman'),
    'req_none': ('Not required', 'Gerekmez'),
    'capture': ('Use PCB selection', 'PCB seçimini al'),
    'capture_tip': ('Select closed shapes, rectangles, circles, polygons or zones on the PCB '
                    '(any layer, including User layers) and press this button.',
                    'PCB’de kapalı şekil, dikdörtgen, daire, poligon veya zon seç '
                    '(User katmanları dahil herhangi bir katman) ve bu düğmeye bas.'),
    'selection_none': ('No area captured', 'Alan alınmadı'),
    'selection_count': ('{n} area item(s) captured', '{n} alan öğesi alındı'),
    'copper_clearance': ('Copper clearance (mm)', 'Bakır boşluğu (mm)'),
    'hole_clearance': ('Hole to hole (mm)', 'Delik-delik (mm)'),
    'edge_clearance': ('Board edge (mm)', 'Kart kenarı (mm)'),
    'opt_same_pads': ('Avoid pads of the same net', 'Aynı netin padlerinden kaçın'),
    'opt_other_zones': ('Also avoid other-net zones on inner span layers',
                        'Aradaki katmanlarda da diğer net zonlarından kaçın'),
    'opt_other_zones_tip': ('Other-net zones on the start and end layers are always avoided. '
                            'Off: on the inner layers the via may pass through other-net planes, '
                            'which are refilled around it.',
                            'Başlangıç ve bitiş katmanlarındaki diğer net zonlarından her zaman kaçınılır. '
                            'Kapalı: aradaki katmanlarda via diğer net düzlemlerinin içinden geçebilir; '
                            'düzlem via etrafında yeniden doldurulur.'),
    'opt_replace': ('Replace vias from an earlier run (same net and span)',
                    'Önceki çalıştırmanın vialarını değiştir (aynı net ve aralık)'),
    'opt_refill_before': ('Refill zones before calculating', 'Hesaplamadan önce zonları doldur'),
    'opt_refill_after': ('Refill zones after placing', 'Yerleştirdikten sonra zonları doldur'),
    'preview': ('Preview', 'Önizle'),
    'place': ('Place vias', 'Viaları yerleştir'),
    'close': ('Close', 'Kapat'),
    'status_ready': ('Choose the net, layer span and area, then press Preview.',
                     'Neti, katman aralığını ve alanı seç, sonra Önizle’ye bas.'),
    'status_stale': ('Settings changed. Press Preview again before placing.',
                     'Ayarlar değişti. Yerleştirmeden önce tekrar Önizle’ye bas.'),
    'status_plan': ('{n} {kind} vias, {start} → {end}, net {net}. {blocked} positions skipped by clearances.',
                    '{n} adet {kind} via, {start} → {end}, net {net}. Boşluk kuralları nedeniyle {blocked} konum atlandı.'),
    'status_working': ('Reading the board…', 'Kart okunuyor…'),
    'status_refilling': ('Refilling zones…', 'Zonlar dolduruluyor…'),
    'status_placed': ('{n} vias placed as one undo step (Ctrl+Z reverts). Group: {group}',
                      '{n} via tek geri alma adımı olarak yerleştirildi (Ctrl+Z geri alır). Grup: {group}'),
    'status_placed_separate_group': ('{n} vias placed. Undo twice to remove the group and the vias. Group: {group}',
                                     '{n} via yerleştirildi. Grup ve vialar için iki kez geri al. Grup: {group}'),
    'status_placed_ungrouped': ('{n} vias placed (Ctrl+Z reverts), but KiCad did not group them, so '
                                '"Replace" cannot find them later; use the Existing vias tab. {error}',
                                '{n} via yerleştirildi (Ctrl+Z geri alır) ama KiCad onları gruplamadı; '
                                '"Değiştir" seçeneği sonra bulamaz, Mevcut vialar sekmesini kullan. {error}'),
    'status_removed': ('{n} earlier vias were replaced.', '{n} önceki via değiştirildi.'),
    'legend': ('Grey: area · Green: allowed · Dots: vias', 'Gri: alan · Yeşil: izinli · Noktalar: vialar'),
    'confirm_place': ('Place {n} {kind} vias ({start} → {end}) on net {net}?',
                      '{net} netine {n} adet {kind} via ({start} → {end}) yerleştirilsin mi?'),
    'warn_micro_span': ('Microvias usually connect adjacent layers only; this span is wider.',
                        'Mikroviallar genelde yalnız komşu katmanları bağlar; bu aralık daha geniş.'),
    'warn_many': ('This will place {n} vias. Continue?', '{n} via yerleştirilecek. Devam edilsin mi?'),
    'err_connect': ('Could not connect to the KiCad PCB editor.\nOpen a PCB and enable the API server in '
                    'Preferences → Plugins.\n\n{error}',
                    'KiCad PCB düzenleyicisine bağlanılamadı.\nBir PCB aç ve Tercihler → Eklentiler içinde '
                    'API sunucusunu etkinleştir.\n\n{error}'),
    'err_api': ('KiCad reported an error while {action}:\n{error}',
                'KiCad şu işlem sırasında hata bildirdi: {action}\n{error}'),
    'err_busy': ('KiCad stayed busy for 30 seconds while {action}.\n\n'
                 'Wait for zone filling to finish, close open KiCad dialogs (DRC, properties, …) '
                 'and press Esc to end any active tool, then try again.\n\n{error}',
                 'KiCad, şu işlem sırasında 30 saniye boyunca meşgul kaldı: {action}.\n\n'
                 'Zon doldurmanın bitmesini bekle, KiCad’de açık pencereleri (DRC, özellikler vb.) '
                 'kapat ve etkin bir araç varsa Esc ile bitir, sonra tekrar dene.\n\n{error}'),
    'err_layers': ('The board needs at least two copper layers.', 'Kartta en az iki bakır katman olmalı.'),
    'err_net': ('Choose a net.', 'Bir net seç.'),
    'err_net_missing': ('Net "{net}" is not on this board.', '"{net}" neti bu kartta yok.'),
    'err_span_range': ('Choose valid copper layers.', 'Geçerli bakır katmanları seç.'),
    'err_span_same': ('Start and end layers must differ.', 'Başlangıç ve bitiş katmanı farklı olmalı.'),
    'err_size': ('Diameter and drill must be greater than zero.', 'Çap ve delik sıfırdan büyük olmalı.'),
    'err_drill': ('The drill must be smaller than the via diameter.', 'Delik via çapından küçük olmalı.'),
    'err_spacing': ('Spacing must be greater than zero.', 'Aralık sıfırdan büyük olmalı.'),
    'err_spacing_overlap': ('Spacing is smaller than the via diameter; vias would overlap.',
                            'Aralık via çapından küçük; vialar üst üste biner.'),
    'err_spacing_hole': ('Spacing minus drill is below the hole-to-hole clearance.',
                         'Aralık eksi delik, delik-delik boşluğundan küçük.'),
    'err_negative': ('Clearances cannot be negative.', 'Boşluklar negatif olamaz.'),
    'err_pattern': ('Unknown pattern.', 'Bilinmeyen desen.'),
    'err_area': ('Unknown area setting.', 'Bilinmeyen alan ayarı.'),
    'err_copper_none': ('"Net copper overlap" needs net copper on the start/end or every span layer.',
                        '"Net bakır çakışması" için başlangıç/bitiş veya aralıktaki her katmanda net bakırı gerekir.'),
    'err_rows': ('Fence rows must be at least 1.', 'Çit sırası en az 1 olmalı.'),
    'err_no_copper': ('Net {net} has no filled copper on: {layers}.\nFill zones (B) or enable '
                      '"Refill zones before calculating".',
                      '{net} netinin şu katmanlarda dolu bakırı yok: {layers}.\nZonları doldur (B) veya '
                      '"Hesaplamadan önce zonları doldur" seçeneğini aç.'),
    'err_no_overlap': ('The net copper on the required layers does not overlap with room for a via.',
                       'Gerekli katmanlardaki net bakırı bir via sığacak kadar çakışmıyor.'),
    'err_no_selection': ('Select area shapes or zones on the PCB and press "Use PCB selection".',
                         'PCB’de alan şekilleri veya zonları seç ve "PCB seçimini al" düğmesine bas.'),
    'err_no_board': ('The Edge.Cuts outline is missing or not closed.', 'Edge.Cuts sınırı yok veya kapalı değil.'),
    'err_empty_area': ('The placement area is empty after clearances.', 'Boşluklardan sonra yerleşim alanı boş kaldı.'),
    'err_no_candidates': ('No via position fits in the area. Try a smaller spacing or diameter.',
                          'Alana hiçbir via konumu sığmıyor. Daha küçük aralık veya çap dene.'),
    'err_all_blocked': ('All {count} candidate positions are blocked by other copper, holes or keepouts.',
                        '{count} aday konumun tamamı başka bakır, delik veya yasak alan tarafından engelleniyor.'),
    'err_too_many': ('{count} vias exceed the limit of {limit}. Increase the spacing.',
                     '{count} via {limit} sınırını aşıyor. Aralığı artır.'),
    'err_created': ('KiCad accepted {got} of {want} vias. The change was rolled back.',
                    'KiCad {want} vianın yalnız {got} tanesini kabul etti. Değişiklik geri alındı.'),
    'err_via_layers': ('KiCad did not keep the requested via layers ({detail}). The change was rolled back.',
                       'KiCad istenen via katmanlarını korumadı ({detail}). Değişiklik geri alındı.'),
    'err_board_changed': ('The board changed since the preview. Press Preview again.',
                          'Önizlemeden sonra kart değişti. Tekrar Önizle’ye bas.'),
    'err_value': ('Invalid number: {field}', 'Geçersiz sayı: {field}'),
    'act_read': ('reading the board', 'kart okunurken'),
    'act_place': ('placing vias', 'vialar yerleştirilirken'),
    'act_refill': ('refilling zones', 'zonlar doldurulurken'),
    'act_selection': ('reading the selection', 'seçim okunurken'),
    'grp_props': ('Via properties', 'Via özellikleri'),
    'front': ('Front', 'Ön'),
    'back': ('Back', 'Arka'),
    'prop_tenting': ('Tenting', 'Tenting (maske)'),
    'prop_covering': ('Covering', 'Kaplama (covering)'),
    'prop_plugging': ('Plugging', 'Tıkama (plugging)'),
    'prop_capping': ('Capping', 'Kapama (capping)'),
    'prop_filling': ('Filling', 'Doldurma (filling)'),
    'prop_front_tenting': ('Front tenting', 'Ön tenting'),
    'prop_back_tenting': ('Back tenting', 'Arka tenting'),
    'prop_front_covering': ('Front covering', 'Ön kaplama'),
    'prop_back_covering': ('Back covering', 'Arka kaplama'),
    'prop_front_plugging': ('Front plugging', 'Ön tıkama'),
    'prop_back_plugging': ('Back plugging', 'Arka tıkama'),
    'prop_annular': ('Annular rings', 'Halkalar (annular)'),
    'val_rules': ('From board stackup', 'Kart katman yapısından'),
    'val_yes': ('Yes', 'Evet'),
    'val_no': ('No', 'Hayır'),
    'ann_keep': ('All copper layers', 'Tüm bakır katmanlar'),
    'ann_remove_except_ends': ('Start, end and connected layers', 'Başlangıç, bitiş ve bağlı katmanlar'),
    'ann_remove': ('Connected layers only', 'Yalnız bağlı katmanlar'),
    'ann_ends_only': ('Start and end layers only', 'Yalnız başlangıç ve bitiş katmanları'),
    'err_props': ('Unknown via property value.', 'Bilinmeyen via özelliği değeri.'),
    'err_via_props': ('KiCad did not keep these via properties: {detail}. The change was rolled back.',
                      'KiCad şu via özelliklerini korumadı: {detail}. Değişiklik geri alındı.'),
    'grp_changes': ('Change properties of found vias', 'Bulunan viaların özelliklerini değiştir'),
    'keep_hint': ('keep', 'aynı kalsın'),
    'val_keep': ('Keep', 'Aynı kalsın'),
    'update_found': ('Apply changes', 'Değişiklikleri uygula'),
    'confirm_update': ('Change these properties on {n} vias?', '{n} viada şu özellikler değiştirilsin mi?'),
    'status_updated': ('{n} vias updated as one undo step (Ctrl+Z reverts).',
                       '{n} via tek geri alma adımıyla güncellendi (Ctrl+Z geri alır).'),
    'err_no_changes': ('Choose at least one property to change.', 'Değiştirilecek en az bir özellik seç.'),
    'act_update': ('updating vias', 'vialar güncellenirken'),
    'undo_update': ('Update {n} vias', '{n} via güncelle'),
    'tab_place': ('Place vias', 'Via yerleştir'),
    'tab_manage': ('Existing vias', 'Mevcut vialar'),
    'manage_hint': ('Find vias already on the board, including ones you placed by hand, by net, '
                    'layer span and type. Then select them on the PCB, change their properties or delete '
                    'them, each in one undo step.',
                    'Kartta zaten bulunan viaları (elle yerleştirdiklerin dahil) net, katman aralığı ve '
                    'tipe göre bul. Sonra PCB’de seç, özelliklerini değiştir veya sil; her işlem tek '
                    'geri alma adımıdır.'),
    'grp_filter': ('Filter', 'Filtre'),
    'any_net': ('Any net', 'Tüm netler'),
    'any_span': ('Any layer span', 'Tüm katman aralıkları'),
    'kind_any': ('Any type', 'Tüm tipler'),
    'scope': ('Where', 'Nerede'),
    'scope_board': ('Whole board', 'Tüm kart'),
    'scope_area': ('Inside captured area', 'Alınan alanın içinde'),
    'scope_selected': ('Only vias selected on the PCB', 'Yalnız PCB’de seçili vialar'),
    'include_locked': ('Include locked vias', 'Kilitli viaları dahil et'),
    'opt_refill_delete': ('Refill zones after changing or deleting',
                          'Değiştirdikten veya sildikten sonra zonları doldur'),
    'find': ('Find', 'Bul'),
    'select_pcb': ('Select on PCB', 'PCB’de seç'),
    'delete': ('Delete', 'Sil'),
    'legend_manage': ('Red: matching vias · Grey: captured area', 'Kırmızı: eşleşen vialar · Gri: alınan alan'),
    'status_manage': ('Set the filter and press Find.', 'Filtreyi ayarla ve Bul’a bas.'),
    'status_stale_manage': ('Filter changed. Press Find again.', 'Filtre değişti. Tekrar Bul’a bas.'),
    'status_found': ('{n} vias match: net {net}, {span}.', '{n} via eşleşti: net {net}, {span}.'),
    'status_none_found': ('No via matches: net {net}, {span}.', 'Eşleşen via yok: net {net}, {span}.'),
    'status_locked_skipped': ('{n} locked vias were left out.', '{n} kilitli via dışarıda bırakıldı.'),
    'status_selected': ('{n} vias selected on the PCB.', '{n} via PCB’de seçildi.'),
    'status_deleted': ('{n} vias deleted as one undo step (Ctrl+Z reverts).',
                       '{n} via tek geri alma adımıyla silindi (Ctrl+Z geri alır).'),
    'confirm_delete': ('Delete {n} vias (net {net}, {span})?', '{n} via silinsin mi (net {net}, {span})?'),
    'act_delete': ('deleting vias', 'vialar silinirken'),
    'undo_delete': ('Delete {n} vias', '{n} via sil'),
    'undo_message': ('Blind via stitching: {n} vias on {net}', 'Kör via dikişi: {net} netinde {n} via'),
}


def preferences_path():
    base = Path(os.environ.get('APPDATA') or Path.home() / '.config')
    return base / 'blind-via-stitching' / 'preferences.json'


def read_preferences(path=None):
    try:
        data = json.loads(Path(path or preferences_path()).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_preferences(data, path=None):
    target = Path(path or preferences_path())
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, indent=1), encoding='utf-8')
        temporary.replace(target)
    except OSError:
        pass


def _initial_language():
    language = read_preferences().get('language')
    if language in ('en', 'tr'):
        return language
    try:
        import locale
        code = (locale.getlocale()[0] or '').lower()
    except (ValueError, TypeError):
        code = ''
    return 'tr' if code.startswith('tr') or code.startswith('turkish') else 'en'


_language = _initial_language()


def get_language():
    return _language


def set_language(language):
    global _language
    if language not in ('en', 'tr'):
        raise ValueError('Unsupported language')
    _language = language


def tr(key, language=None, **values):
    entry = MESSAGES.get(key)
    if entry is None:
        text = key
    else:
        text = entry[1 if (language or _language) == 'tr' else 0]
    return text.format(**values) if values else text
