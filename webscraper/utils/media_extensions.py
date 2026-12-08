import mimetypes

import config


def get_extensions_for_type():
    return_list = set()
    general_type = config.EXCLUDED_URL_EXTENSIONS
    # Python's own table of types: mimetypes.types_map also holds the system's mime.types once anything has called
    # mimetypes.init(), which on some systems would class pages such as .xhtml as files to skip
    types_map = mimetypes.MimeTypes().types_map[True]
    for ext in types_map:
        if types_map[ext].split('/')[0] in general_type:
            return_list.add(ext.lower())
    return return_list


media_extensions_list = get_extensions_for_type()
