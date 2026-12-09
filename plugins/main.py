"""KiCad IPC action entrypoint."""
from pathlib import Path
import sys
import tempfile
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    import wx
    app = wx.App(False)
    try:
        from adapter import KiCadAdapter
        from gui import MainFrame
        frame = MainFrame(KiCadAdapter())
        frame.Show()
        app.MainLoop()
    except Exception as error:  # noqa: BLE001 - last-resort report for the user
        Path(tempfile.gettempdir(), 'blind-via-stitching-error.log').write_text(
            traceback.format_exc(), encoding='utf-8')
        from i18n import tr
        wx.MessageBox(tr('err_connect', error=error), tr('title'), wx.OK | wx.ICON_ERROR)


if __name__ == '__main__':
    main()
