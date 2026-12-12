import { requestStatus, type ReviewRequest } from '../api/reviewRequests'
import StatusMark from './StatusMark'

/** Status pengajuan, ditambah label "Tanpa AI" bila ROCAN memverifikasinya tanpa AI karena review AI gagal. */
export default function RequestStatusMark({ request }: { request: Pick<ReviewRequest, 'status' | 'verified_without_ai'> }) {
  return (
    <span className="status-pengajuan">
      <StatusMark {...requestStatus(request.status)} />
      {request.verified_without_ai && (
        <span className="label-tanpa-ai" title="Review AI gagal; seluruh item dinilai ROCAN tanpa AI">Tanpa AI</span>
      )}
    </span>
  )
}
