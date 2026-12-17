import { Download, Printer } from "lucide-react";
import { Alert, Button, Modal } from "@/components/ui";

export interface Credential { name: string; username: string; temporary_password: string; lrn?: string }

function toCsv(rows: Credential[]) {
  const esc = (v: string) => `"${String(v).replace(/"/g, '""')}"`;
  return ["name,username,temporary_password", ...rows.map((r) => [r.name, r.username, r.temporary_password].map(esc).join(","))].join("\r\n");
}

/** Shows newly issued temporary passwords exactly once. They are never retrievable again from the server. */
export function CredentialsDialog({ rows, onClose }: { rows: Credential[]; onClose: () => void }) {
  function downloadCsv() {
    const url = URL.createObjectURL(new Blob([toCsv(rows)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "temporary-passwords.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <Modal open={rows.length > 0} onClose={onClose} title="Temporary sign-in credentials" size="lg"
      footer={<>
        <Button variant="outline" icon={Printer} onClick={() => window.print()}>Print</Button>
        <Button variant="outline" icon={Download} onClick={downloadCsv}>Download CSV</Button>
        <Button onClick={onClose}>Done</Button>
      </>}>
      <Alert tone="warning" title="Shown only once">
        Hand these to the account owners privately. Each user must change the password at first sign-in. Store any printed or downloaded copy securely and destroy it after distribution.
      </Alert>
      <div className="mt-3 max-h-80 overflow-auto">
        <table className="table-base">
          <thead><tr><th>Name</th><th>Username</th><th>Temporary password</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.username}><td>{r.name}</td><td className="font-mono">{r.username}</td><td className="font-mono">{r.temporary_password}</td></tr>)}</tbody>
        </table>
      </div>
    </Modal>
  );
}
