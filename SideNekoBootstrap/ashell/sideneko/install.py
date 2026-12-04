"""Provision and install the SideNeko app and its extensions."""
import time
import os
import pkgutil
from concurrent.futures import ThreadPoolExecutor

from . import catalog, der, state
from .apple import portal as portal_mod
from .device import services
from .log import line as log
from .sign import bundle, codesign
from types import SimpleNamespace

KEEP_IT = "Don't revoke anything"

class InstallError(Exception):
    pass

class Shared:
    """What one install, or one refresh pass, asks Apple once for every app:
    the certificate, and the team's App IDs (ones the task makes join them)."""

    def __init__(self, cert, app_ids):
        self.cert, self.app_ids = cert, app_ids

class Context:
    """`ask(title, message, options)`: the user's pick (None cancels);
    `status(text)`, `progress(text, pct)` for the page."""

    def __init__(self, portal, team, udid, device_name, ask, status, progress):
        self.portal, self.team, self.udid, self.device_name = portal, team, udid, device_name
        self.ask, self.status, self.progress = ask, status, progress

def date(unix):
    return time.strftime("%Y-%m-%d", time.gmtime(unix))

def certificate(ctx):
    """The certificate sideneko signs with. When the Apple Account has no room
    for a new one (7460), the user picks one to revoke: none is revoked
    without asking."""
    team = ctx.team.id
    try:
        return ctx.portal.certificate(team)
    except portal_mod.PortalError as e:
        if e.code != portal_mod.CERTS_FULL:
            raise InstallError(str(e))
    certs = ctx.portal.certificate_list(team)
    labels = ["Revoke %s%s (…%s)" % (c.name, ", until %s" % date(c.expires) if c.expires else "", c.serial[-6:])
              for c in certs]
    message = ("Revoke one so sideneko can make its own? Apps signed with it stop opening until they're signed "
               "again.")
    pick = ctx.ask("No room for another certificate", message, labels + [KEEP_IT])
    if pick not in labels:
        raise InstallError("Stopped. Nothing was revoked.")
    c = certs[labels.index(pick)]
    ctx.status("Revoking the certificate")
    log("install: revoking certificate %s (%s)" % (c.serial, c.name))
    ctx.portal.revoke(team, c.serial)
    return ctx.portal.certificate(team)

def shared(ctx):
    """The certificate, this iPhone registered with the team, and the team's
    App IDs, at the same time."""
    ctx.status("Registering this iPhone and getting the certificate")
    team = ctx.team.id
    with ThreadPoolExecutor(3) as pool:
        cert = pool.submit(certificate, ctx)
        device = pool.submit(ctx.portal.ensure_device, team, ctx.udid, ctx.device_name)
        app_ids = pool.submit(ctx.portal.app_ids, team)
        try:
            device.result()
        except portal_mod.PortalError as e:
            raise InstallError("Apple wouldn't register this iPhone (%s)." % e)
        return Shared(cert.result(), app_ids.result())

def new_identifier(original, team):
    """The identifier the app gets: its own with the team after it."""
    return original if original.endswith("." + team) else "%s.%s" % (original, team)

def extension_identifier(ext, main_old, main_new):
    """Each extension's identifier under the app's new one."""
    if ext.startswith(main_old + "."):
        return "%s.%s" % (main_new, ext[len(main_old) + 1:])
    return "%s.%s" % (main_new, ext.rsplit(".", 1)[-1] or "extension")

INTERMEDIATES = ("AppleWWDRCAG3.cer", "AppleWWDRCAG4.cer", "AppleWWDRCAG5.cer", "AppleWWDRCAG6.cer",
                 "AppleWWDRCAG2.cer")
ROOTS = ("AppleRootCA.cer", "AppleRootCAG3.cer")


def _cert(name):
    return pkgutil.get_data(__package__, "certs/" + name)

def chain(leaf):
    """Apple's intermediate and root for the certificate Apple issued."""
    info = der.cert_info(leaf)
    for name in INTERMEDIATES:
        cert = _cert(name)
        try:
            i = der.cert_info(cert)
        except ValueError:
            continue
        if i.subject != info.issuer:
            continue
        out = [cert]
        for root in ROOTS:
            r = _cert(root)
            if der.cert_info(r).subject == i.issuer:
                out.append(r)
                break
        return out
    raise InstallError("the certificate Apple issued chains to an Apple CA sideneko doesn't know")

def signed_path():
    """Where a task's signed IPA is written (one task at a time), removed once
    it's installed."""
    return state.path("signed.ipa")

def install(session, prepared, status):
    """Installs the signed IPA, and removes it."""
    try:
        services.install(session, prepared.ipa, status)
    except (services.ServiceError, OSError, Exception) as e:
        m = str(e).lower()
        if "maximum number of installed apps" in m or "maximum number of apps for free" in m:
            raise InstallError("A free Apple Account can have 3 apps at once. Delete one, then try again.")
        if "applicationverificationfailed" in m:
            raise InstallError("iOS refused the app's signature (%s). Try again." % e)
        raise InstallError("iOS wouldn't install the app (%s)." % e)
    finally:
        try:
            os.remove(prepared.ipa)
        except OSError:
            pass

def sign(ctx, shared, ipa_path):
    ipa = bundle.Ipa(ipa_path, lambda n, t: ctx.progress("Reading SideNeko", n * 100 // max(t, 1)))
    main = ipa.main_app()
    if main.id != catalog.BUNDLE_ID:
        raise InstallError("The verified IPA does not contain SideNeko.")
    team = ctx.team.id
    main_new = new_identifier(main.id, team)
    planned = {}
    for item in ipa.bundles():
        if item.kind == bundle.FRAMEWORK:
            continue
        identifier = main_new if item.dir == main.dir else extension_identifier(item.id, main.id, main_new)
        ctx.status("Provisioning " + item.name)
        app_id = next((entry for entry in shared.app_ids if entry.identifier == identifier), None)
        if app_id is None:
            if ctx.team.free and len(shared.app_ids) >= portal_mod.FREE_APP_IDS:
                raise InstallError("This Apple Account has used all its free App IDs for this week.")
            app_id = ctx.portal.add_app_id(team, identifier, item.name)
            shared.app_ids.append(app_id)
        profile = ctx.portal.profile(team, app_id)
        entitlements = bundle.profile_plist(profile).get("Entitlements")
        if not isinstance(entitlements, dict) or entitlements.get("application-identifier") != team + "." + identifier:
            raise InstallError("Apple returned a profile for a different app identifier.")
        planned[item.dir] = bundle.Signing(identifier, profile, dict(entitlements))

    cert = shared.cert
    leaf = der.cert_info(cert.der)
    identity = codesign.Identity(cert.der, chain(cert.der), cert.key, team,
                                der.name_value(leaf.subject, "2.5.4.3") or "")
    target = signed_path()
    packing = bundle.sign(ipa, bundle.Plan(identity, planned, {}, []), target,
                          lambda n, t: ctx.progress("Signing SideNeko", n * 100 // max(t, 1)))
    ipa.write(packing)
    return SimpleNamespace(ipa=target)
