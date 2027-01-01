#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a dependency-free VSIX from an explicit source list."""
import json
from pathlib import Path
import sys
import zipfile
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
SOURCES = ("package.json", "extension.js", "project.js", "README.md",
           "example/app.crates", "example/src/main.rt", "example/src/result.rt")


def build(out):
    manifest = json.loads((HERE / "package.json").read_text())
    name, version = manifest["name"], manifest["version"]
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{name}" Version="{version}" Publisher="{manifest['publisher']}" />
    <DisplayName>{escape(manifest['displayName'])}</DisplayName>
    <Description xml:space="preserve">{escape(manifest['description'])}</Description>
    <Categories>{','.join(manifest['categories'])}</Categories>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{manifest['engines']['vscode']}" />
    </Properties>
    <License>extension/LICENSE.txt</License>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code" /></Installation>
  <Dependencies />
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true" />
    <Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true" />
  </Assets>
</PackageManifest>
"""
    contents = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="vsixmanifest" ContentType="text/xml" />
  <Default Extension="json" ContentType="application/json" />
  <Default Extension="js" ContentType="application/javascript" />
  <Default Extension="md" ContentType="text/markdown" />
  <Default Extension="txt" ContentType="text/plain" />
  <Default Extension="rt" ContentType="text/plain" />
  <Default Extension="crates" ContentType="text/plain" />
</Types>
"""
    files = {"extension.vsixmanifest": xml.encode(), "[Content_Types].xml": contents.encode()}
    for filename in SOURCES:
        files["extension/" + filename] = (HERE / filename).read_bytes()
    for filename in ("LICENSE", "NOTICE"):
        files["extension/" + filename + ".txt"] = (HERE.parents[1] / filename).read_bytes()
    out.mkdir(parents=True, exist_ok=True)
    artifact = out / f"{name}-{version}.vsix"
    with zipfile.ZipFile(artifact, "w") as archive:
        for path, data in sorted(files.items()):
            # Fixed date, file permissions and storage mode across builds.
            entry = zipfile.ZipInfo(path)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return artifact


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 package.py OUTPUT_DIRECTORY")
    print(build(Path(sys.argv[1])))
