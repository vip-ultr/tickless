import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";
import { CaptionEditor } from "@/components/CaptionEditor";
import { AdSlot } from "@/components/AdSlot";
import { ConsentBanner } from "@/components/ConsentBanner";

export const metadata = {
  title: "Caption - Generate English captions for videos | Tickless",
  description:
    "Upload a video and get an English caption in the length and tone you choose. Real speech-to-text, optional frame reading, hashtags optional. Free, no account, no history.",
  alternates: { canonical: "/caption" },
};

const STEPS = [
  {
    n: "1",
    title: "Upload a video",
    body: "MP4, MOV, WebM, or MKV, up to 250 MB and 30 minutes. There is no link mode yet — uploads only.",
  },
  {
    n: "2",
    title: "We transcribe the speech",
    body: "Free speech-to-text turns the audio into a transcript. If there is hardly any talking, we ask you for a few frames instead.",
  },
  {
    n: "3",
    title: "Pick length, tone, and hashtags",
    body: "Short, medium, or long; professional, casual, bold, or playful; and up to 15 hashtags if you want them.",
  },
  {
    n: "4",
    title: "Copy or download",
    body: "Get the caption instantly. It is AI-written, so give it a read before you publish.",
  },
];

export default function CaptionPage() {
  return (
    <>
      <Navbar />
      <ConsentBanner />
      <main className="mx-auto max-w-3xl px-5">
        <AdSlot slot="leaderboard" className="pt-6" />
        <section className="pt-10 md:pt-16">
          <p className="mb-4 text-sm font-medium tx-accent">Caption any video</p>
          <h1 className="text-3xl font-extrabold leading-tight tracking-tight md:text-5xl">
            Speech in. <span className="tx-accent">Caption out</span>.
          </h1>
          <p className="mt-5 max-w-xl text-base tx-muted md:text-lg">
            Upload a video and we transcribe the speech, read a few frames when there is
            hardly any talking, and write an English caption in the length and tone you
            pick. Hashtags optional. Nothing is stored on our side.
          </p>
          <div className="mt-10">
            <CaptionEditor />
          </div>
        </section>

        <AdSlot slot="in_content" className="mt-16" />

        <section className="mt-16">
          <h2 className="text-2xl font-extrabold tracking-tight md:text-3xl">How it works</h2>
          <ol className="mt-6 grid gap-4 sm:grid-cols-2">
            {STEPS.map((step) => (
              <li key={step.n} className="glass rounded-2xl p-5">
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[oklch(0.78_0.16_195_/_0.18)] text-sm font-extrabold tx-accent">
                  {step.n}
                </span>
                <h3 className="mt-3 font-semibold">{step.title}</h3>
                <p className="mt-2 text-sm leading-relaxed tx-muted">{step.body}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="mt-10 glass rounded-2xl p-5 md:p-6">
          <h2 className="text-lg font-extrabold">Good to know</h2>
          <ul className="mt-4 space-y-3 text-sm leading-relaxed tx-muted">
            <li>
              <span className="tx">English only for now.</span> Other languages are on the
              roadmap, not live yet.
            </li>
            <li>
              <span className="tx">AI can be wrong.</span> Transcripts and captions may miss
              accents, jargon, or context. Review everything before you publish, and do not
              let the caption make claims the video does not support.
            </li>
            <li>
              <span className="tx">Free while the AI free tier covers it.</span> If the
              provider&apos;s free limits are reached, the job will tell you and you can try
              again later. We do not add a paid step without your approval.
            </li>
            <li>
              <span className="tx">No account, no history.</span> Jobs live in memory for up
              to an hour and then disappear. Close the tab and an unfinished job is gone.
            </li>
            <li>
              <span className="tx">You need rights to the video.</span> Only upload content
              you own or have permission to use.
            </li>
          </ul>
        </section>
      </main>
      <Footer />
    </>
  );
}