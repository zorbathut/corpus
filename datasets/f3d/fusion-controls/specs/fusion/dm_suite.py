# SPDX-License-Identifier: CC0-1.0
import os as _os_s, sys as _sys_s
_sys_s.path.insert(0, _os_s.path.dirname(_os_s.path.abspath(__file__)))
import dm_scrub as SCRUB
# CC0 control-suite runner. Job: queue/suite_job.json beside this file {cases, bases, out, ids?, time_limit_s?, redo?}
# Each case: new empty design -> base steps -> case step 'F' -> local .f3d export -> close(False) -> blank the unused bytes of the export
# -> open it as a new local document # -> readback -> close(False). Never saved to the cloud.
import adsk.core, adsk.fusion, datetime, json, os, sys, time, traceback, importlib, hashlib, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
Q = os.path.join(HERE, 'queue')
SCRIPTS = ('dm_blank.py', 'dm_scrub.py', 'dm_suite.py', 'suite_core.py', 'suite_readback.py', 'suite_recipes.py', 'suite_serialize.py')
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _load():
    import dm_blank, suite_core, suite_recipes, suite_serialize, suite_readback
    importlib.reload(SCRUB)
    importlib.reload(dm_blank)
    importlib.reload(suite_core)
    importlib.reload(suite_recipes)
    importlib.reload(suite_serialize)
    importlib.reload(suite_readback)
    return suite_core, suite_recipes, suite_readback


def sha256(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def blank_export(path):
    """Blank the export in place. The folder `raw` beside it keeps the file as Fusion wrote it."""
    import dm_blank
    raw = os.path.join(os.path.dirname(path), 'raw')
    os.makedirs(raw, exist_ok=True)
    shutil.copyfile(path, os.path.join(raw, os.path.basename(path)))
    before = sha256(path)
    done = dm_blank.blank_file(path)
    return {'sha256_as_exported': before, 'sha256': sha256(path), 'material_packages': done['packages'], 'blanked_bytes': done['bytes']}


def script_hashes():
    """SHA-256 of each script with LF line ends, and of the list of these hashes."""
    files = {}
    for name in SCRIPTS:
        with open(os.path.join(HERE, name), 'rb') as fh:
            files[name] = hashlib.sha256(fh.read().replace(b'\r\n', b'\n')).hexdigest()
    lines = ''.join('%s  %s\n' % (files[n], n) for n in SCRIPTS)
    return {'all': hashlib.sha256(lines.encode()).hexdigest(), 'files': files}


def job_images():
    path = json.load(open(os.path.join(Q, 'suite_job.json'))).get('images', r'C:\Temp\f3d_controls')
    os.makedirs(path, exist_ok=True)
    return path


def open_export(app, path):
    im = app.importManager
    return im.importToNewDocument(im.createFusionArchiveImportOptions(path))


def check_expect(exp, rb, failed):
    if not exp:
        return []
    bad = []
    if exp.get('error'):
        if not failed:
            bad.append('expected an error, built without one')
        return bad
    if 'volume_mm3' in exp:
        v = rb['volume_mm3']
        if abs(v - exp['volume_mm3']) > max(0.01, 1e-5 * abs(exp['volume_mm3'])):
            bad.append('volume %.4f != expected %.4f' % (v, exp['volume_mm3']))
    if 'body_count' in exp and rb['body_count'] != exp['body_count']:
        bad.append('body_count %d != expected %d' % (rb['body_count'], exp['body_count']))
    return bad


def run(context):
    app = adsk.core.Application.get()
    res = {'done': [], 'more': False}
    try:
        job = json.load(open(os.path.join(Q, 'suite_job.json')))
        core, recs, rbk = _load()
        out_dir = job['out']
        os.makedirs(out_dir, exist_ok=True)
        bases = json.load(open(job['bases'], encoding='utf-8'))
        cases = [json.loads(l) for l in open(job['cases'], encoding='utf-8') if l.strip()]
        if job.get('ids'):
            want = set(job['ids'])
            cases = [c for c in cases if c['id'] in want]
        cases = [c for c in cases if c.get('mode', 'api') == 'api']
        prog_path = os.path.join(out_dir, 'progress.jsonl')
        done = {}
        if os.path.exists(prog_path):
            for l in open(prog_path, encoding='utf-8'):
                if l.strip():
                    r = json.loads(l)
                    done[r['id']] = r
        redo = set(job.get('redo', []))
        cur_path = os.path.join(out_dir, 'current.txt')
        if os.path.exists(cur_path):
            crashed = open(cur_path).read().strip()
            if crashed and crashed not in done:
                rec = {'id': crashed, 'status': 'failed', 'error': 'Fusion stopped (crash or hang) while building this case', 'crash': True}
                open(prog_path, 'a', encoding='utf-8').write(SCRUB.dumps(rec) + '\n')
                done[crashed] = rec
            os.remove(cur_path)
        t0 = time.time()
        limit = job.get('time_limit_s', 60)
        for c in cases:
            cid = c['id']
            if cid in done and cid not in redo:
                continue
            if time.time() - t0 > limit:
                res['more'] = True
                break
            open(cur_path, 'w').write(cid)
            rec = build_case(app, core, recs, rbk, c, bases, out_dir)
            open(prog_path, 'a', encoding='utf-8').write(SCRUB.dumps(rec) + '\n')
            os.remove(cur_path)
            res['done'].append({k: rec.get(k) for k in ('id', 'status', 'error', 'expect_mismatch', 'export_mismatch', 'api_errors', 'secs')})
    except Exception:
        res['error'] = traceback.format_exc()
    SCRUB.dump(res, open(os.path.join(Q, 'suite_result.json'), 'w'), indent=1)


def build_case(app, core, recs, rbk, c, bases, out_dir):
    cid = c['id']
    t0 = time.time()
    rec = {'id': cid, 'recipe': c['recipe'], 'base': c['base']}
    orient = _find_orientation(c) or 'z_up'
    result = {'schema_version': rbk.SCHEMA_VERSION, 'id': cid,
              'license': 'CC0 1.0 (synthetic; built from the suite spec in a new empty design through the Fusion API)',
              'app_version': app.version, 'built_utc': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'script_sha256': script_hashes(),
              'units': rbk.UNITS, 'orientation': orient, 'case': c,
              'cloud': 'never saved; exported locally with FusionArchiveExportOptions; every document closed without saving'}
    docs = []
    failed = None
    gp = app.preferences.generalPreferences
    orient_restore = gp.defaultModelingOrientation
    try:
        # orientation must be set before the design exists
        orients = adsk.core.DefaultModelingOrientations
        gp.defaultModelingOrientation = orients.ZUpModelingOrientation if orient == 'z_up' else orients.YUpModelingOrientation
        docs.append(app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType))
        design = adsk.fusion.Design.cast(app.activeProduct)
        design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        design.fusionUnitsManager.distanceDisplayUnits = adsk.fusion.DistanceUnits.MillimeterDistanceUnits
        # Fusion stores the full path of an inserted image, so the images lie in a neutral folder.
        images = job_images()
        ctx = core.Ctx(design, cid, images)
        try:
            for st in bases[c['base']]['steps']:
                recs.do_step(ctx, st)
            main = {'id': 'F', 'recipe': c['recipe'], 'params': c.get('params', {}), 'refs': c.get('refs', {})}
            recs.do_step(ctx, main)
        except core.Unsupported as e:
            failed = ('unsupported', str(e))
        except Exception as e:
            failed = ('failed', str(e) if isinstance(e, core.StepError) else '%s: %s' % (type(e).__name__, e))
        expect_err = bool((c.get('expect') or {}).get('error'))
        if failed and not expect_err:
            rec.update(status=failed[0], error=failed[1])
            result.update(status=failed[0], error=failed[1])
        else:
            if failed:
                result['expected_error'] = failed[1]
            result['steps'] = [{'step': sid, 'recipe': name, 'object': rbk.tname(obj), 'name': rbk.g(lambda: obj.name),
                                'timeline_index': rbk.g(lambda: obj.timelineObject.index)} for sid, name, obj in ctx.made]
            result['notes'] = ctx.notes
            result['api_required_defaults'] = ctx.defaults_used
            result['before_export'] = rbk.totals(design)
            path = os.path.join(out_dir, cid + '.f3d')
            if os.path.exists(path):
                os.remove(path)
            result['export_ok'] = design.exportManager.execute(design.exportManager.createFusionArchiveExportOptions(path))
            result['file'] = cid + '.f3d'
            if not result['export_ok']:
                raise core.StepError('the export failed')
            docs.pop().close(False)
            result['file_blanked'] = blank_export(path)
            docs.append(open_export(app, path))
            design = adsk.fusion.Design.cast(app.activeProduct)
            rb, unknown = rbk.readback(design, set(c.get('readback', [])))
            result['readback'] = rb
            result['api_errors'] = rbk.api_errors(rb)
            rec['api_errors'] = len(result['api_errors'])
            result['expect'] = c.get('expect')
            result['expect_mismatch'] = check_expect(c.get('expect'), rb, bool(failed))
            result['export_mismatch'] = ['%s: %r before the export, %r in the opened export' % (k, v, rb[k])
                                         for k, v in result['before_export'].items() if v != rb[k]]
            if unknown:
                result['unknown_types'] = unknown
                raise core.StepError('the readback met types without a rule: ' + ', '.join(sorted(unknown)))
            rec['status'] = result['status'] = 'built'
            for k in ('expect_mismatch', 'export_mismatch'):
                if result[k]:
                    rec[k] = result[k]
            rec.update(volume_mm3=rb['volume_mm3'], body_count=rb['body_count'])
    except Exception as e:
        text = str(e) if isinstance(e, core.StepError) else 'runner: ' + traceback.format_exc()[-900:]
        rec.update(status='failed', error=text)
        result.update(status='failed', error=text)
    finally:
        for doc in docs:
            try:
                doc.close(False)
            except Exception:
                pass
        try:
            gp.defaultModelingOrientation = orient_restore
        except Exception:
            pass
    rec['secs'] = result['secs'] = round(time.time() - t0, 1)
    with open(os.path.join(out_dir, cid + '.json'), 'w', encoding='utf-8') as fh:
        SCRUB.dump(result, fh, indent=1)
    return rec


def _find_orientation(c):
    def walk(steps):
        for s in steps or []:
            if s.get('recipe') == 'doc_settings' and 'orientation' in (s.get('params') or {}):
                return s['params']['orientation']
            p = s.get('params') or {}
            r = walk(p.get('steps')) or walk(p.get('setup')) or walk(p.get('after'))
            if r:
                return r
        return None
    if c['recipe'] == 'doc_settings' and 'orientation' in c.get('params', {}):
        return c['params']['orientation']
    return walk([{'recipe': c['recipe'], 'params': c.get('params', {})}])
