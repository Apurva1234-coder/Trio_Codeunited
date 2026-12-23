import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import "./theme.css";
import "./polish.css";
import "./workflows.css";
import "./fluid.css";
import "./project-refinement.css";

export const metadata: Metadata = {
  title: "BriefReady — From scattered conversations to development-ready clarity",
  description: "Turn client conversations into evidence-backed, editable project briefs.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
