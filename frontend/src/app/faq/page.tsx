import type { Metadata } from "next";
import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";

export const metadata: Metadata = {
  title: "FAQ - Tickless",
  description: "Questions about Tickless, answered. Free TikTok, Instagram and YouTube downloads without the watermark.",
};

const FAQS = [
  {
    q: "Is Tickless free?",
    a: "Yes. There is no charge, no trial, and no card required. Ads cover the server costs and nothing more.",
  },
  {
    q: "Do I need an account or an app?",
    a: "No. Tickless runs in your browser. There is nothing to sign up for and nothing to install.",
  },
  {
    q: "How does the no-watermark part work?",
    a: "TikTok, Instagram and YouTube store a clean version of the video on their own servers, which is the copy their apps play. Tickless fetches that clean version for you. Nothing is edited or re-recorded, so quality stays intact.",
  },
  {
    q: "What links are supported?",
    a: "TikTok links (tiktok.com/@user/video/123, short links like vm.tiktok.com/xxxx), Instagram links (instagram.com/reel/xxxx, instagram.com/p/xxxx), and YouTube links (youtube.com/watch?v=..., youtu.be/..., or Shorts). Links copied straight from the app&apos;s Share menu work.",
  },
  {
    q: "Does it work with Instagram?",
    a: "Yes. Paste an Instagram Reel or video post link in the same box and Tickless detects it automatically. Public posts only. Photo carousels work too, and you can save each image or hit Select all to take the whole set.",
  },
  {
    q: "Does it work with YouTube?",
    a: "Yes. Paste a YouTube link (youtube.com/watch?v=..., a youtu.be/... link, or a Shorts link) in the same box. Most public videos work; age-restricted, private or member-only videos may fail. The audio-only option works too.",
  },
  {
    q: "Can I download the audio only?",
    a: "Yes. When a video is ready you can choose to save just the audio as an MP3.",
  },
  {
    q: "Do you store the videos I download?",
    a: "No. Tickless does not keep the videos or a record of what you download. The file goes from the platform to your device.",
  },
  {
    q: "Why is the first download sometimes slow?",
    a: "On the free server plan the backend sleeps after a quiet period and takes a few seconds to wake up. After that first request it is fast.",
  },
  {
    q: "Can I download photo slideshows?",
    a: "Yes. Paste a TikTok or Instagram photo post link and every image shows up as its own item. Save one at a time, or hit Select all to stage every image and then Download to get the whole set.",
  },
  {
    q: "Can I make a caption for my own video?",
    a: "Yes. Upload a video (MP4, MOV, WebM, or MKV) up to 250 MB and 30 minutes. Caption generation is English-only for now, and link mode is not available yet.",
  },
  {
    q: "What if my video has little speech?",
    a: "The tool will ask you to choose up to 3 frames. It reads what is visible and combines that with the transcript when there is enough of one. You can also choose to use the transcript only when it has enough words.",
  },
  {
    q: "Does the caption tool cost money?",
    a: "It is free to use while the AI provider&apos;s free tier covers it. If those limits are reached you will see a message and can try again later. We do not add a paid step without your approval.",
  },
  {
    q: "Are my videos kept by the caption tool?",
    a: "No. The caption tool does not use accounts or keep history. Uploads and results are temporary: the file is removed when the job finishes or within an hour, and results live in memory for up to an hour.",
  },
  {
    q: "Is this legal?",
    a: "Tickless is a tool. Download content you own or have permission to use, and respect the rights of creators. See the Copyright page for details.",
  },
  {
    q: "Can I advertise on Tickless?",
    a: "Yes. There are three static placements with published sizes and formats, and rates are quoted per campaign rather than posted publicly. See the Advertise page for the spec and the contact address.",
  },
];

// FAQPage structured data. Google requires it to mirror the visible Q&A
// exactly, so it is derived from the same FAQS constant the <details> list
// renders from instead of being kept in sync by hand. The "<" escape is the
// documented way to stop a value containing "</script>" from closing the tag.
const FAQ_PAGE_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: FAQS.map((f) => ({
    "@type": "Question",
    name: f.q,
    acceptedAnswer: { "@type": "Answer", text: f.a },
  })),
};

export default function FaqPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-3xl px-5 pt-16">
        <h1 className="text-3xl font-extrabold tracking-tight md:text-5xl">
          Questions, <span className="tx-brand">answered</span>.
        </h1>
        <div className="mt-10 flex flex-col gap-4">
          {FAQS.map((f) => (
            <details key={f.q} className="glass group rounded-2xl px-6 py-5">
              <summary className="cursor-pointer list-none font-semibold marker:content-none">
                {f.q}
              </summary>
              <p className="mt-3 text-sm leading-relaxed tx-muted">{f.a}</p>
            </details>
          ))}
        </div>
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(FAQ_PAGE_JSON_LD).replace(/</g, "\\u003c"),
          }}
        />
      </main>
      <Footer />
    </>
  );
}
