"""Render plugins/icon.svg to the PCM icon (64 px) and toolbar icons (24/48 px)."""
from pathlib import Path
import wx
import wx.svg


def render(root=None):
    root = Path(root or Path(__file__).resolve().parents[1] / 'plugins')
    app = wx.App(False)  # noqa: F841 - wx needs an app for bitmaps
    artwork = wx.svg.SVGimage.CreateFromFile(str(root / 'icon.svg'))
    for size, name in ((24, 'toolbar-24.png'), (48, 'toolbar-48.png'), (64, 'icon.png')):
        bitmap = artwork.ConvertToBitmap(scale=size / 64, width=size, height=size)
        if not bitmap.SaveFile(str(root / name), wx.BITMAP_TYPE_PNG):
            raise RuntimeError(f'Could not save {name}')
        print(root / name)


if __name__ == '__main__':
    render()
