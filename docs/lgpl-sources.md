# LGPL source archives for the macOS app

LGPL 2.1, section 6(d): when the app is offered for download from a place, the source of the LGPL libraries in it
has to be offered from the same place. **Host these files beside the public download** (and beside any copy handed
to testers). Nothing has been uploaded yet.

All are the unmodified archives pygame 2.6.1 builds its macOS wheel from; every one except pygame itself was
checked against the SHA-512 pinned in pygame's `buildconfig/manylinux-build/docker_base/*/*.sha512`.

| Component | File | Official URL | SHA-256 |
|---|---|---|---|
| pygame 2.6.1 (GitHub tag) | `pygame-2.6.1.tar.gz` | <https://github.com/pygame/pygame/archive/refs/tags/2.6.1.tar.gz> | `6a5dd68af93a11ba6eb35c971fa220bf253cebf63b1f54cbe697b30fae9c7c72` |
| GLib 2.80.0 | `glib-2.80.0.tar.xz` | <https://download.gnome.org/sources/glib/2.80/glib-2.80.0.tar.xz> | `8228a92f92a412160b139ae68b6345bd28f24434a7b5af150ebe21ff587a561d` |
| GNU gettext 0.21 | `gettext-0.21.tar.gz` | <https://ftp.gnu.org/gnu/gettext/gettext-0.21.tar.gz> | `c77d0da3102aec9c07f43671e60611ebff89a996ef159497ce8e59d075786b12` |
| libsndfile 1.1.0 | `libsndfile-1.1.0.tar.xz` | <https://github.com/libsndfile/libsndfile/releases/download/1.1.0/libsndfile-1.1.0.tar.xz> | `0f98e101c0f7c850a71225fb5feaf33b106227b3d331333ddc9bacee190bcf41` |
| mpg123 1.30.2 | `mpg123-1.30.2.tar.bz2` | <https://downloads.sourceforge.net/sourceforge/mpg123/mpg123-1.30.2.tar.bz2> | `c7ea863756bb79daed7cba2942ad3b267a410f26d2dfbd9aaf84451ff28a05d7` |
| FluidSynth 2.2.8 | `fluidsynth-2.2.8.tar.gz` | <https://github.com/FluidSynth/fluidsynth/archive/refs/tags/v2.2.8.tar.gz> | `7c29a5cb7a2755c8012d941d1335da7bda957bbb0a86b7c59215d26773bb51fe` |
| SDL_mixer 2.6.3 (contains TiMidity, used under the LGPL) | `SDL2_mixer-2.6.3.tar.gz` | <https://www.libsdl.org/projects/SDL_mixer/release/SDL2_mixer-2.6.3.tar.gz> | `7a6ba86a478648ce617e3a5e9277181bc67f7ce9876605eea6affd4a0d6eea8f` |

The pygame archive also holds the scripts that build the libraries (`buildconfig/manylinux-build` and
`buildconfig/macdependencies`). GitHub generates the two tag archives on request, so host the downloaded copy
rather than relying on the checksum of a later download.

If the pygame or numpy pins in `requirements-build.txt` change, redo this list and `THIRD-PARTY-NOTICES.txt`.
`tools/check_app.py` fails the release when a binary in the app is not named in the notices, or the other way round.
