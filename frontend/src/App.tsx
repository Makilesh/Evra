import { type CSSProperties, type Ref, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { AssistantView } from "@/components/AssistantView";
import { notesOff, onEvent } from "@/bridge";
import { Banner } from "@/components/Banner";
import { DocumentsView } from "@/components/DocumentsView";
import { MeetingList } from "@/components/MeetingList";
import { MeetingView } from "@/components/MeetingView";
import { PromisesView } from "@/components/PromisesView";
import { Rail, type Page } from "@/components/Rail";
import { SettingsView } from "@/components/SettingsView";
import { SetupPage } from "@/components/SetupView";
import { TalkElsewhere } from "@/components/TalkStrip";
import { WelcomeCard } from "@/components/WelcomeCard";
import { padLines } from "@/notepad";
import { strings, talkStateText } from "@/strings";
import { initialTheme } from "@/theme";
import { useDocuments } from "@/useDocuments";
import { useEvra } from "@/useEvra";
import { useSetup } from "@/useSetup";
import { useTalk } from "@/useTalk";

/** The meeting a promise opened: on its note, or on its transcript at the line it came from. */
interface Opened {
  meetingId: string;
  utteranceId: string | null;
}

// The main window: the green rail on the left; on the pad, the open meeting, the Promises
// page, the Assistant, Documents or Settings. Until setup is behind the owner, the welcome card sits over it.
export default function App() {
  const {
    state,
    assistant,
    people,
    setMeetingPerson,
    promises,
    promisesUnread,
    promisesSetAside,
    openPromises,
    refreshPromises,
    renamePerson,
    removePerson,
    select,
    startRecording,
    stopRecording,
    writeNote,
    writeChatNote,
    ask,
    prepareAsk,
    rename,
    setItemStatus,
    editNotes,
    dismissStartError,
    refreshMics,
    setTheme,
    setOwnerName,
    setWebAnswers,
    setReminders,
    setNoteModel,
    loadNoteModels,
    reloadSettings,
    openDataFolder,
  } = useEvra();
  const setup = useSetup(reloadSettings);
  const documents = useDocuments(); // kept while other pages are open: a removal's hold runs on
  const talk = useTalk(); // while other pages are open too: a talk that runs is never out of sight
  const [page, setPage] = useState<Page>("meeting");
  const [setupOpen, setSetupOpen] = useState(false); // the setup page, opened from Settings
  const [opened, setOpened] = useState<Opened | null>(null);
  const settingsButton = useRef<HTMLButtonElement>(null);
  const beforeSettings = useRef<Page>("meeting"); // the page closing Settings goes back to
  // The welcome card, over the app from the first frame on a first run: decided once, as setup's
  // state first comes in. Setup done or put off, the card leaves on its own and is not back.
  const [welcomeOpen, setWelcomeOpen] = useState<boolean | null>(null);
  if (welcomeOpen === null && setup.state.loaded) setWelcomeOpen(!setup.state.done);
  const greeting = useRef<HTMLHeadingElement>(null);
  const welcomeLeft = useRef(false);

  // A page that shows promises (the Promises page, the Assistant's list answers) reads them again
  // as it opens: a read that failed has another go. The Assistant reads its starters again too;
  // its open chat needs no reading, as the hook keeps it current.
  const { readStarters } = assistant;
  const readFor = useCallback(
    (next: Page) => {
      if (next === "promises" || next === "assistant") void refreshPromises();
      if (next === "assistant") readStarters();
    },
    [refreshPromises, readStarters],
  );

  const { leave: leaveTalk } = talk;
  const showPage = useCallback(
    (next: Page) => {
      if (next === "settings" && page !== "settings") beforeSettings.current = page;
      if (next !== "settings") setSetupOpen(false); // a run goes on; Settings shows it
      setOpened(null); // a meeting opened from a promise opens as usual the next time
      readFor(next);
      setPage(next);
    },
    [page, readFor],
  );
  /** Another page opened ends a talk. */
  const openPage = useCallback(
    (next: Page) => {
      if (next !== "assistant") leaveTalk();
      showPage(next);
    },
    [showPage, leaveTalk],
  );

  // A talk shows in its own chat, and the page goes there only for one started here (a new chat's,
  // once Python has made it) or found running as the window opens. Any other, one that was left and
  // still runs, shows over whatever is open, and the page stays.
  const talkChat = talk.state?.chat_id ?? "";
  const { showTalk, reread } = assistant;
  const openChatId = assistant.open?.chat.id ?? null;
  const goTo = talk.goes && talkChat !== "" && openChatId === null ? talkChat : null;
  if (goTo && page !== "assistant") setPage("assistant");
  useEffect(() => {
    if (goTo) void showTalk(goTo);
  }, [goTo, showTalk]);
  const talkHere = page === "assistant" && (openChatId === null ? talk.follow : openChatId === talkChat || (talk.follow && !talkChat));
  const main = useRef<HTMLElement>(null);
  const talkElsewhere = talk.state && !talkHere ? (assistant.chats?.find((c) => c.id === talkChat)?.title ?? strings.newChat) : null;
  // Some of a talk may not have been told to a window that was slow or hidden: its chat has it all.
  useEffect(() => {
    if (talk.endings > 0) void reread();
  }, [talk.endings, reread]);
  // A talk's note is ready: its chat offers to open it.
  useEffect(() => onEvent("note.ready", () => void reread()), [reread]);
  useEffect(() => {
    const comesBack = () => {
      if (document.visibilityState === "visible") void reread();
    };
    document.addEventListener("visibilitychange", comesBack);
    return () => document.removeEventListener("visibilitychange", comesBack);
  }, [reread]);

  const closeSettings = useCallback(() => {
    setPage(beforeSettings.current);
    readFor(beforeSettings.current);
    settingsButton.current?.focus();
  }, [readFor]);

  // A promise's meeting, on its note, or on its transcript at the line the promise came from.
  const openMeeting = useCallback(
    (meetingId: string, utteranceId?: string) => {
      openPage("meeting");
      setOpened({ meetingId, utteranceId: utteranceId ?? null });
      select(meetingId);
    },
    [openPage, select],
  );

  // A reminder's notification was clicked: its tasks, on Promises.
  const [reminded, setReminded] = useState<string[]>([]);
  useEffect(
    () =>
      onEvent("reminder.opened", (payload) => {
        setReminded((payload as { ids: string[] }).ids);
        openPage("promises");
      }),
    [openPage],
  );

  const { openChat } = assistant;
  const openTaskChat = useCallback(
    (chatId: string) => {
      openPage("assistant");
      void openChat(chatId);
    },
    [openPage, openChat],
  );

  const closeWelcome = useCallback(() => {
    welcomeLeft.current = true;
    setWelcomeOpen(false);
  }, []);
  // The focus goes to the greeting once the app can take it again: it was inert until now. It
  // moves in the commit that removes the welcome, never a task later, so it is never on the page.
  useLayoutEffect(() => {
    if (welcomeOpen !== false || !welcomeLeft.current) return;
    welcomeLeft.current = false;
    greeting.current?.focus();
  }, [welcomeOpen]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (welcomeOpen) return; // the app's shortcuts wait for the welcome to leave
      const chord = (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey;
      if ((event.ctrlKey || event.metaKey) && event.key === ",") {
        event.preventDefault();
        openPage("settings");
      } else if (chord && event.key.toLowerCase() === "j") {
        event.preventDefault(); // WebView2's own Ctrl+J opens its downloads
        openPage("assistant");
      } else if (chord && event.key.toLowerCase() === "d") {
        event.preventDefault(); // as Ctrl+J: the web view never acts on it itself
        openPage("documents");
      } else if (event.key === "Escape" && page === "settings") {
        if (setupOpen) setSetupOpen(false);
        else closeSettings();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [page, openPage, closeSettings, setupOpen, welcomeOpen]);

  if (state.bridgeError) {
    return (
      <main className="grid h-full place-items-center p-10">
        <div className="w-full max-w-xl">
          <Banner message={strings.bridgeDown} hint={state.bridgeError} />
        </div>
      </main>
    );
  }
  if (!setup.state.loaded) return <main className="h-full" />; // a moment: setup_state is quick
  const { recording, detail } = state;
  const liveId = recording.state === "recording" ? (recording.meeting_id ?? null) : null;
  const isLive = detail !== null && detail.meeting.id === liveId;
  const noModel = notesOff(state.settings); // "Set up later" or "Transcripts only"
  const canWrite =
    detail !== null && !isLive && recording.state === "idle" && detail.utterances.length > 0 && !noModel;
  const openSetup = () => {
    if (setup.state.run?.state === "done") setup.choose(); // a finished run: start at the choices
    if (page !== "settings") openPage("settings"); // from a meeting's note: Settings is behind it
    setSetupOpen(true);
  };
  const writingIds = Object.keys(state.noteStatus).filter((id) => state.noteStatus[id].stage);
  const welcome = welcomeOpen === true;
  return (
    <>
      <div className="grid h-full grid-cols-[var(--rail-w)_minmax(0,1fr)]" inert={welcome}>
        <Rail
          appName={state.appName}
          recording={recording}
          levels={state.levels}
          mics={state.mics}
          startError={state.startError}
          onStart={(mic) => {
            leaveTalk(startRecording(mic)); // a recording ends the talk by itself, and says why
            showPage("meeting");
          }}
          onStop={() => void stopRecording()}
          onDismissError={dismissStartError}
          onRefreshMics={() => void refreshMics()}
          page={page}
          onOpenPage={openPage}
          promiseCount={openPromises}
          settingsButtonRef={settingsButton}
          webAnswers={state.settings?.web_answers}
        >
          <MeetingList
            meetings={state.meetings}
            selectedId={page === "meeting" ? state.selectedId : null}
            liveId={liveId}
            writingIds={writingIds}
            onSelect={(id) => {
              openPage("meeting");
              select(id);
            }}
          />
        </Rail>
        <main ref={main} className="flex min-h-0 min-w-0 flex-col">
          <div className="min-h-0 flex-1">
            {page === "assistant" ? (
              <AssistantView
                assistant={assistant}
                talk={talk}
                talkElsewhere={talkElsewhere}
                promises={promises}
                promisesUnread={promisesUnread}
                onStatus={(itemId, status) => void setItemStatus(itemId, status)}
                onOpenMeeting={openMeeting}
                onWriteNote={async (chatId) => {
                  const meetingId = await writeChatNote(chatId);
                  if (meetingId) openMeeting(meetingId);
                  return meetingId !== null;
                }}
                onSetUp={noModel ? openSetup : undefined}
                ollamaApp={state.settings?.ollama_app === true}
                webAnswers={state.settings?.web_answers}
              />
            ) : page === "documents" ? (
              <DocumentsView docs={documents} />
            ) : page === "promises" ? (
              <PromisesView
                promises={promises}
                setAside={promisesSetAside}
                unread={promisesUnread}
                onStatus={(itemId, status) => void setItemStatus(itemId, status)}
                onOpenMeeting={openMeeting}
                onOpenChat={openTaskChat}
                reminded={reminded}
                onSetUp={noModel ? openSetup : undefined}
              />
            ) : page === "settings" && setupOpen ? (
              <SetupPage
                setup={setup}
                firstRun={false}
                onClose={() => setSetupOpen(false)}
                onFinished={() => {
                  void setup.finish();
                  setSetupOpen(false);
                }}
              />
            ) : page === "settings" && state.settings ? (
              <SettingsView
                appName={state.appName}
                settings={state.settings}
                noteModels={state.noteModels}
                error={state.settingsError}
                onTheme={(theme) => void setTheme(theme)}
                onOwnerName={(name) => void setOwnerName(name)}
                onWebAnswers={(on) => void setWebAnswers(on)}
                onReminders={(change) => void setReminders(change)}
                onNoteModel={(model) => void setNoteModel(model)}
                onLoadModels={loadNoteModels}
                onOpenFolder={openDataFolder}
                setupRun={setup.state.run && setup.state.run.state !== "done" ? setup.state.run : null}
                onOpenSetup={openSetup}
                onClose={closeSettings}
              />
            ) : detail ? (
              <MeetingView
                key={detail.meeting.id}
                detail={detail}
                isLive={isLive}
                noteStatus={state.noteStatus[detail.meeting.id]}
                hints={state.hints[detail.meeting.id]}
                canWrite={canWrite}
                notes={padLines(state.notes[detail.meeting.id], detail.notes)}
                notesFailed={state.notesSaveFailed[detail.meeting.id] === true}
                onWrite={() => void writeNote(detail.meeting.id)}
                onSetUp={noModel ? openSetup : undefined}
                onRename={(title) => rename(detail.meeting.id, title)}
                onAsk={(text) => ask(detail.meeting.id, text)}
                onPrepareAsk={() => prepareAsk(detail.meeting.id)}
                onItemStatus={(itemId, status) => void setItemStatus(itemId, status)}
                onNotes={(lines) => editNotes(detail.meeting.id, lines)}
                people={people}
                onSetPerson={(name) => setMeetingPerson(detail.meeting.id, name)}
                onRenamePerson={renamePerson}
                onRemovePerson={removePerson}
                openAt={opened?.meetingId === detail.meeting.id ? opened.utteranceId : null}
                focusTab={opened?.meetingId === detail.meeting.id}
                noteWriting={writingIds.length > 0}
              />
            ) : state.ready && state.meetings.length === 0 ? (
              <Welcome ref={greeting} name={state.settings?.owner_name ?? ""} />
            ) : state.ready ? (
              <p className="px-[var(--gutter)] pt-[30px] text-muted">{strings.selectMeeting}</p>
            ) : null}
          </div>
          {talk.state && talkElsewhere !== null && page !== "assistant" && (
            <TalkElsewhere talk={talk} state={talk.state} title={talkElsewhere} next={() => main.current?.querySelector<HTMLElement>("h1")} className="measure-pad w-full pb-6 short:pb-3" />
          )}
          {/* always there, so that its first words are read out; the Assistant has its own */}
          <p aria-live="polite" data-talk-says className="sr-only">
            {talk.state && talkElsewhere !== null && page !== "assistant" && `${strings.talkStill(talkElsewhere)}. ${talkStateText(talk.state, talk.ending)}`}
          </p>
        </main>
      </div>
      {welcome && (
        <WelcomeCard
          setup={setup}
          name={state.settings?.owner_name ?? ""}
          theme={state.settings?.theme ?? initialTheme()}
          onTheme={(theme) => void setTheme(theme)}
          onNamed={() => void reloadSettings()}
          onClosed={closeWelcome}
        />
      )}
    </>
  );
}

// First run: what pressing Record will do, on the same rule the note uses; by name, once the
// welcome has asked it. The welcome card leaves the focus on its title.
function Welcome({ name, ref }: { name: string; ref?: Ref<HTMLHeadingElement> }) {
  // the rail's chords, in the rail's order
  const shortcuts = [
    { keys: strings.searchShortcut, label: strings.searchShortcutHelp },
    { keys: strings.assistantShortcut, label: strings.assistant },
    { keys: strings.documentsShortcut, label: strings.documents },
    { keys: strings.settingsShortcut, label: strings.settings },
  ];
  return (
    <div className="enter h-full overflow-y-auto px-[var(--gutter)] pt-[30px]">
      <h1
        ref={ref}
        tabIndex={-1}
        className="max-w-[18ch] font-display text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.95] font-extrabold text-balance outline-none"
      >
        {name ? strings.welcomeTitleNamed(name) : strings.welcomeTitle}
      </h1>
      <ol className="mt-8 max-w-[34rem]">
        {strings.welcomeSteps.map((step, index) => (
          <li key={step} className="welcome-step grid grid-cols-[2.5rem_minmax(0,1fr)]" style={{ "--i": index } as CSSProperties}>
            <span className="on-rule flex justify-center pt-[7px]">
              <span className="detent" />
            </span>
            <p className="pb-5 pl-2">{step}</p>
          </li>
        ))}
      </ol>
      <ul aria-label={strings.shortcuts} className="mt-6 flex flex-wrap gap-x-6 gap-y-2 pl-[3rem] text-[13px] leading-5 text-muted">
        {shortcuts.map((shortcut) => (
          <li key={shortcut.keys} className="flex items-center gap-2">
            <span className="kbd">{shortcut.keys}</span>
            {shortcut.label}
          </li>
        ))}
      </ul>
    </div>
  );
}
