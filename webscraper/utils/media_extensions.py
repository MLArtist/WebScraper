import mimetypes

import config

# the downloads among the application/* types: documents, archives, programs and data files. Python's table of
# application/* types also holds suffixes that can end the names of ordinary pages, such as .me, .ms, .sh and .rdf
APPLICATION_EXTENSIONS = {
    # documents
    ".pdf", ".doc", ".docx", ".dot", ".xls", ".xlsx", ".xlb", ".ppt", ".pptx", ".pps", ".ppsx", ".pot", ".ppa",
    ".pwz", ".wiz", ".odt", ".ods", ".odp", ".rtf", ".epub", ".ps", ".eps", ".ai", ".dvi",
    # archives
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".gtar", ".cpio", ".shar", ".ustar",
    # programs
    ".exe", ".dll", ".msi", ".dmg", ".apk", ".deb", ".rpm", ".iso", ".jar", ".wasm", ".swf", ".pyc",
    # scripts and data that are not pages
    ".js", ".mjs", ".json", ".webmanifest", ".m3u", ".m3u8", ".ram", ".h5", ".hdf", ".p12", ".pfx", ".p7c",
}


def get_extensions_for_type():
    return_list = set()
    general_type = config.EXCLUDED_URL_EXTENSIONS
    # Python's own table of types: mimetypes.types_map also holds the system's mime.types once anything has called
    # mimetypes.init(), which on some systems would class pages such as .xhtml as files to skip
    types_map = mimetypes.MimeTypes().types_map[True]
    for ext in types_map:
        category = types_map[ext].split('/')[0]
        if category in general_type and category != "application":
            return_list.add(ext.lower())
    if "application" in general_type:
        return_list |= APPLICATION_EXTENSIONS
    return return_list


media_extensions_list = get_extensions_for_type()
