"""Build the Autodesk App Store package: dist/SkadisHooksGenerator.bundle and a zip of it.

Run: python3 make_bundle.py
The bundle is PackageContents.xml plus a Contents folder holding the add-in. The version comes from the add-in's
manifest, so bump it there before each submission. UPGRADE_CODE must stay the same across versions.
"""

import json
import os
import shutil
import zipfile
from xml.sax.saxutils import quoteattr

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "SkadisHooksGenerator"
UPGRADE_CODE = "{F984E657-30E9-4FB2-8CC0-3A893418D0B6}"
URL = "https://github.com/wailay/skadis-hooks-generator"
DESCRIPTION = "Adds IKEA SKADIS pegboard hooks to any flat face, joined to the body or as separate insert or slider parts."
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")

PACKAGE_CONTENTS = """<?xml version="1.0" encoding="utf-8"?>
<ApplicationPackage SchemaVersion="1.0"
	ProductType="Application"
	AutodeskProduct="Fusion360"
	Name={name}
	Description={description}
	AppVersion={version}
	Author={author}
	AppNameSpace={namespace}
	HelpFile="./Contents/docs/Help.html"
	OnlineDocumentation={url}
	ProductCode="*"
	UpgradeCode={upgrade}>
	<CompanyDetails Name={author} Url={url} Email="" />
	<RuntimeRequirements SupportPath="./Contents/docs" OS="win64|mac" Platform="Fusion360" SeriesMin="" />
	<Components>
		<RuntimeRequirements SupportPath="./Contents/docs" OS="win64|mac" Platform="Fusion360" SeriesMin="" />
		<ComponentEntry AppName={name} Version={version} ModuleName={module} AppDescription={description} />
	</Components>
</ApplicationPackage>
"""


def main():
    src = os.path.join(ROOT, NAME)
    manifest = json.load(open(os.path.join(src, f"{NAME}.manifest")))
    dist = os.path.join(ROOT, "dist")
    bundle = os.path.join(dist, f"{NAME}.bundle")
    shutil.rmtree(dist, ignore_errors=True)
    shutil.copytree(src, os.path.join(bundle, "Contents"), ignore=SKIP)
    with open(os.path.join(bundle, "PackageContents.xml"), "w", encoding="utf-8") as f:
        f.write(PACKAGE_CONTENTS.format(**{k: quoteattr(v) for k, v in {
            "name": NAME, "description": DESCRIPTION, "version": manifest["version"], "author": manifest["author"],
            "namespace": f"com.autodesk.exchange.Fusion360.{NAME}", "url": URL, "upgrade": UPGRADE_CODE,
            "module": f"./Contents/{NAME}.manifest"}.items()}))
    archive = os.path.join(dist, f"{NAME}-{manifest['version']}.bundle.zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, _, files in os.walk(bundle):
            for name in sorted(files):
                path = os.path.join(folder, name)
                z.write(path, os.path.relpath(path, dist))
    print(f"built {os.path.relpath(bundle, ROOT)} and {os.path.relpath(archive, ROOT)} (version {manifest['version']})")


if __name__ == "__main__":
    main()
