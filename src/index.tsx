import {
  ButtonItem,
  DialogButton,
  Field,
  Focusable,
  ModalRoot,
  PanelSection,
  PanelSectionRow,
  TextField,
  ToggleField,
  showModal,
  staticClasses,
} from "@decky/ui";
import { callable, definePlugin, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaUnlock } from "react-icons/fa";

type Entry = { ip: string; host: string };
type State = { enabled: boolean; entries: Entry[]; applied: boolean; conflicts: string[] };
type TestResult = Entry & { ok: boolean; detail: string };

declare const SteamClient: any;

const getState = callable<[], State>("get_state");
const setEnabled = callable<[enabled: boolean], State>("set_enabled");
const setEntries = callable<[entries: Entry[]], State>("set_entries");
const testEntries = callable<[], TestResult[]>("test_entries");

const IPV4_RE = /^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/;
const HOST_RE =
  /^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$/;

function ipError(ip: string): string | null {
  return IPV4_RE.test(ip.trim()) ? null : "Not a valid IPv4 address (e.g. 23.48.10.112)";
}
function hostError(host: string): string | null {
  return HOST_RE.test(host.trim()) ? null : "Not a valid hostname (e.g. store.steampowered.com)";
}

const errorStyle = { color: "#ff6b6b", fontSize: "12px", marginTop: "4px" };

function EntryModal(props: {
  initial?: Entry;
  onSave: (e: Entry) => Promise<void>;
  onDelete?: () => Promise<void>;
  closeModal?: () => void;
}) {
  const [ip, setIp] = useState(props.initial?.ip ?? "");
  const [host, setHost] = useState(props.initial?.host ?? "");
  const [touched, setTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  const ipErr = ipError(ip);
  const hostErr = hostError(host);

  const save = async () => {
    setTouched(true);
    if (ipErr || hostErr) return;
    setSaving(true);
    try {
      await props.onSave({ ip: ip.trim(), host: host.trim().toLowerCase() });
      props.closeModal?.();
    } catch (e) {
      setServerError(String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalRoot closeModal={props.closeModal}>
      <div className={staticClasses.Title} style={{ marginBottom: "12px" }}>
        {props.initial ? "Edit entry" : "Add entry"}
      </div>
      <TextField label="IP address" value={ip} onChange={(e) => setIp(e.target.value)} />
      {touched && ipErr && <div style={errorStyle}>{ipErr}</div>}
      <div style={{ height: "12px" }} />
      <TextField label="Hostname" value={host} onChange={(e) => setHost(e.target.value)} />
      {touched && hostErr && <div style={errorStyle}>{hostErr}</div>}
      {serverError && <div style={errorStyle}>{serverError}</div>}
      <Focusable style={{ display: "flex", gap: "8px", marginTop: "20px" }} flow-children="horizontal">
        <DialogButton disabled={saving} onClick={save}>
          Save
        </DialogButton>
        {props.onDelete && (
          <DialogButton
            disabled={saving}
            onClick={async () => {
              setSaving(true);
              try {
                await props.onDelete!();
                props.closeModal?.();
              } catch (e) {
                setServerError(String(e));
                setSaving(false);
              }
            }}
          >
            Delete
          </DialogButton>
        )}
        <DialogButton onClick={() => props.closeModal?.()}>Cancel</DialogButton>
      </Focusable>
    </ModalRoot>
  );
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [busy, setBusy] = useState(false);
  const [tests, setTests] = useState<TestResult[] | null>(null);
  const [testing, setTesting] = useState(false);

  const refresh = async () => setState(await getState());
  useEffect(() => {
    refresh().catch((e) => toaster.toast({ title: "Steam Unblock", body: String(e) }));
  }, []);

  if (!state) {
    return (
      <PanelSection>
        <PanelSectionRow>Loading…</PanelSectionRow>
      </PanelSection>
    );
  }

  const saveEntries = async (entries: Entry[]) => {
    setState(await setEntries(entries));
    setTests(null);
  };

  const openEditor = (index?: number) => {
    const initial = index === undefined ? undefined : state.entries[index];
    showModal(
      <EntryModal
        initial={initial}
        onSave={async (e) => {
          const next = [...state.entries];
          if (index === undefined) next.push(e);
          else next[index] = e;
          await saveEntries(next);
        }}
        onDelete={
          index === undefined
            ? undefined
            : async () => saveEntries(state.entries.filter((_, i) => i !== index))
        }
      />
    );
  };

  const status = !state.applied
    ? "Not applied ✗"
    : state.enabled && state.entries.length === 0
      ? "On, but no entries"
      : state.enabled
      ? "Applied ✓"
      : "Off (hosts file untouched)";

  return (
    <>
      <PanelSection title="Override">
        <PanelSectionRow>
          <ToggleField
            label="Enable hosts override"
            checked={state.enabled}
            disabled={busy}
            onChange={async (v) => {
              setBusy(true);
              try {
                setState(await setEnabled(v));
              } catch (e) {
                toaster.toast({ title: "Steam Unblock", body: String(e) });
              } finally {
                setBusy(false);
              }
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="Status" focusable={false}>
            {status}
          </Field>
        </PanelSectionRow>
        {state.conflicts.length > 0 && (
          <PanelSectionRow>
            <Field
              label="⚠ Other lines for these hosts"
              description={
                <>
                  {state.conflicts.map((c) => (
                    <div key={c}>{c}</div>
                  ))}
                  <div>
                    Steam Unblock's entries are first, so they win. Remove these from /etc/hosts if
                    you no longer need them.
                  </div>
                </>
              }
              focusable={false}
            />
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            description="Steam may keep old addresses until it restarts"
            onClick={() => SteamClient.User.StartRestart(false)}
          >
            Restart Steam
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Entries">
        {state.entries.map((e, i) => (
          <PanelSectionRow key={`${e.host}-${i}`}>
            <ButtonItem layout="below" description={e.ip} onClick={() => openEditor(i)}>
              {e.host}
            </ButtonItem>
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => openEditor()}>
            + Add entry
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Test">
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={testing || state.entries.length === 0}
            description="Connects over HTTPS to each IP using its hostname"
            onClick={async () => {
              setTesting(true);
              try {
                setTests(await testEntries());
              } catch (e) {
                toaster.toast({ title: "Steam Unblock", body: String(e) });
              } finally {
                setTesting(false);
              }
            }}
          >
            {testing ? "Testing…" : "Test connections"}
          </ButtonItem>
        </PanelSectionRow>
        {tests?.map((t) => (
          <PanelSectionRow key={`${t.host}-${t.ip}`}>
            <Field label={`${t.ok ? "✓" : "✗"} ${t.host}`} description={t.detail} focusable={false} />
          </PanelSectionRow>
        ))}
      </PanelSection>
    </>
  );
}

export default definePlugin(() => ({
  name: "Steam Unblock",
  titleView: <div className={staticClasses.Title}>Steam Unblock</div>,
  content: <Content />,
  icon: <FaUnlock />,
}));
