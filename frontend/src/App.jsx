import { useEffect, useState } from "react";
import { useData, useRoute } from "./lib/store";
import { MobileNav, OperatorModal, Sidebar, StatusRibbon, Toasts, Topbar } from "./components/Shell";
import Command from "./pages/Command";
import Area from "./pages/Area";
import { Cases, Crews, MapPage, Triage, Voices } from "./pages/Lists";
import Scenarios from "./pages/Scenarios";

export default function App() {
  const { page, param } = useRoute();
  const { operator, lang } = useData();
  const [askOp, setAskOp] = useState(false);

  // first visit: ask who is on duty (every case action is attributed to a named person)
  useEffect(() => { if (!operator) setAskOp(true); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { document.documentElement.lang = lang === "bn" ? "bn" : "en"; }, [lang]);

  const body = {
    command: <Command />,
    map: <MapPage />,
    triage: <Triage />,
    area: <Area id={param} askOperator={() => setAskOp(true)} />,
    cases: <Cases />,
    crews: <Crews />,
    voices: <Voices />,
    scenarios: <Scenarios />,
  }[page] || <Command />;

  return (
    <div className="relative flex h-full">
      <div className="backdrop" />
      <Sidebar page={page} />
      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <Topbar onOperator={() => setAskOp(true)} />
        <main id="main-scroll" className="flex-1 overflow-y-auto">
          <StatusRibbon />
          <div className={page === "map" ? "px-5 pt-6 lg:px-8" : "mx-auto max-w-[1600px] px-5 pb-24 pt-6 md:pb-10 lg:px-8"}>{body}</div>
        </main>
      </div>
      <MobileNav page={page} />
      <Toasts />
      {askOp && <OperatorModal onClose={() => setAskOp(false)} />}
    </div>
  );
}
