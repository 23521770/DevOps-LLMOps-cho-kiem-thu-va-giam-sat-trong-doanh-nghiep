import type { MockUser } from '../types/user';

export const MOCK_USERS: MockUser[] = [
  {
    id: 'user-01',
    username: 'nv_muahang',
    fullName: 'Nguyễn Văn An',
    role: 'staff',
    department: 'Phòng Mua sắm & Cung ứng',
    avatar: '👨‍💼',
    badge: 'Nghiệp vụ Mua sắm',
    description: 'Tra cứu thủ tục mua sắm thiết bị, hạn mức chỉ định thầu, biểu mẫu chào hàng cạnh tranh.',
    privileges: {
      canViewTelemetry: false,
      canDeepInspectCitations: false,
      canExportLegalCitation: false,
      canViewDepartmentAudit: false,
      defaultCategoryId: 'procurement',
      roleHighlight: 'Nghiệp vụ Mua sắm: Tối ưu câu trả lời tóm tắt quy trình mua hàng, hạn mức chỉ định thầu.',
      inputPlaceholder: 'Hỏi về quy trình mua sắm, hạn mức chỉ định thầu, bảo đảm dự thầu (ví dụ: Bảo đảm dự thầu không hoàn trả khi nào?)...'
    }
  },
  {
    id: 'user-02',
    username: 'nv_duan',
    fullName: 'Trần Thị Bình',
    role: 'staff',
    department: 'Ban Quản lý Dự án & Đầu tư',
    avatar: '👩‍💼',
    badge: 'Quản lý Dự án',
    description: 'Tra cứu tiêu chuẩn kỹ thuật gói thầu, điều kiện thực hiện hợp đồng xây lắp và dự án năng lượng.',
    privileges: {
      canViewTelemetry: false,
      canDeepInspectCitations: false,
      canExportLegalCitation: false,
      canViewDepartmentAudit: false,
      defaultCategoryId: 'project',
      roleHighlight: 'Quản lý Dự án: Tra cứu hồ sơ chào thầu kỹ thuật, điều kiện hợp đồng và tiêu chuẩn dự án.',
      inputPlaceholder: 'Hỏi về tiêu chuẩn đánh giá hồ sơ thầu dự án, hình thức tổng thầu xây lắp...'
    }
  },
  {
    id: 'user-03',
    username: 'nv_phapche',
    fullName: 'Lê Hoàng Cường',
    role: 'legal',
    department: 'Phòng Pháp chế & Tuân thủ',
    avatar: '⚖️',
    badge: 'Chuyên viên Pháp chế',
    description: 'Thẩm định hồ sơ pháp lý, soi chiếu trích dẫn điều luật, rà soát căn cứ pháp lý và xuất trích dẫn.',
    privileges: {
      canViewTelemetry: false,
      canDeepInspectCitations: true,
      canExportLegalCitation: true,
      canViewDepartmentAudit: false,
      defaultCategoryId: 'legal',
      roleHighlight: 'Chuyên viên Pháp chế: Được phép soi toàn bộ văn bản gốc Qdrant, trích xuất căn cứ pháp lý và sao chép tờ trình.',
      inputPlaceholder: 'Nhập câu hỏi kèm số hiệu văn bản (Ví dụ: Theo Nghị định 85/2025/NĐ-CP hoặc Thông tư 01/VBHN-BCT quy định điều nào?)...'
    }
  },
  {
    id: 'user-04',
    username: 'quanly_dept',
    fullName: 'Phạm Minh Đức',
    role: 'manager',
    department: 'Trưởng phòng Kế hoạch & Mua sắm',
    avatar: '👔',
    badge: 'Trưởng phòng Quản lý',
    description: 'Theo dõi tổng quan vướng mắc nghiệp vụ của nhân viên và rà soát các câu hỏi thiếu căn cứ.',
    privileges: {
      canViewTelemetry: false,
      canDeepInspectCitations: false,
      canExportLegalCitation: true,
      canViewDepartmentAudit: true,
      defaultCategoryId: 'procurement',
      roleHighlight: 'Trưởng phòng Quản lý: Có quyền xem báo cáo thống kê các câu hỏi nghiệp vụ và vùng thiếu căn cứ.',
      inputPlaceholder: 'Tra cứu quy định thẩm định dự án hoặc theo dõi các thủ tục nội bộ...'
    }
  },
  {
    id: 'user-05',
    username: 'admin_llmops',
    fullName: 'Đỗ Gia Huy',
    role: 'admin',
    department: 'Nhóm Kỹ sư DevOps & LLMOps',
    avatar: '🛠️',
    badge: 'Kỹ sư LLMOps (Admin)',
    description: 'Giám sát chỉ số runtime, độ trễ mô hình (latency), phiên bản KB snapshot, token usage và test guardrails.',
    privileges: {
      canViewTelemetry: true,
      canDeepInspectCitations: true,
      canExportLegalCitation: true,
      canViewDepartmentAudit: true,
      defaultCategoryId: 'llmops',
      roleHighlight: 'Kỹ sư LLMOps: Quyền xem toàn bộ Telemetry (Độ trễ, Tokens, Model, Snapshot ID) và kiểm thử Guardrails.',
      inputPlaceholder: 'Test câu hỏi kiểm thử mô hình, prompt edge cases, kiểm tra guardrails và tracing...'
    }
  }
];
