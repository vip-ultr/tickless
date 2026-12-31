import type { Metadata } from "next";
import { LegalPage } from "@/components/LegalPage";
import { CONTACT_EMAIL } from "@/lib/config";

export const metadata: Metadata = {
  title: "Privacy Policy - Tickless",
  description: "What Tickless collects, what it does not, and your rights.",
};

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy">
      <p>Last updated: 1 August 2026.</p>

      <h2 className="mt-6 text-base font-semibold tx">What we do not collect</h2>
      <p>
        Tickless has no accounts, no sign-up, and no user profiles. We never ask for
        your name, email, or phone number to use the service. The link you paste is
        used only to fetch the media you requested and is not stored.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Caption tool uploads</h2>
      <p>
        The caption tool is upload-only. When you upload a video, the file is held
        temporarily on our backend so we can extract its audio and, if you choose, still
        frames. The audio is sent to Groq, our speech-recognition and AI provider, to
        transcribe it; selected frames and the transcript are sent to Groq to generate the
        caption. If you do not choose frames, no images are sent. We do not store finished
        captions or videos in a database: results are held in memory for up to an hour and
        then deleted, and uploads are purged from temporary storage within an hour or when
        the job finishes. We do not use your uploads for advertising.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Visit analytics</h2>
      <p>
        We measure traffic with cookieless, aggregated analytics. On each page view
        (a page load or an in-app navigation) we compute a salted hash of your IP
        address using SHA-256 with a salt that rotates every UTC day. We never
        store raw IP addresses. Because the salt changes daily, a visitor can only
        be linked to activity within a single day, so records cannot be joined
        across days. This gives us page-view and unique-visitor counts without
        identifying anyone.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Download counts</h2>
      <p>
        When a download completes we record an aggregate counter (platform and media
        type, such as video or audio). No user identifier is attached to these counts.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Who we share data with</h2>
      <p>
        We do not sell data and do not share it with advertisers or third parties for
        marketing. The only data that leaves our systems is what our infrastructure
        providers need to operate the service: Vercel (frontend hosting), Render (backend
        hosting and temporary file storage), and Groq (speech recognition and the language
        model used by the caption tool, which receives audio and any selected frames you
        choose to send). Each provider is bound by its own terms.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Children</h2>
      <p>
        Tickless is not directed at children under 13. If you are below the age of
        digital consent in your country, use Tickless only with parental permission.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Your rights and our lawful basis</h2>
      <p>
        We process the limited data above on the basis of legitimate interest (running
        and improving the service) and, where applicable, consent. Under the EU General
        Data Protection Regulation (GDPR) and the Nigeria Data Protection Act (NDPA)
        2023 you may request information about, or deletion of, any personal data we
        hold. In practice we retain almost none, and we will confirm this on request.
      </p>

      <h2 className="mt-6 text-base font-semibold tx">Contact</h2>
      <p>
        Questions about this policy or a data request can be sent to{" "}
        <a className="underline hover:tx" href={`mailto:${CONTACT_EMAIL}`}>
          {CONTACT_EMAIL}
        </a>
        .
      </p>
    </LegalPage>
  );
}
