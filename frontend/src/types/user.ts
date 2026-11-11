export type UserRole = 'staff' | 'legal' | 'manager' | 'admin';

export interface UserPrivileges {
  canViewTelemetry: boolean;          // Chỉ kỹ sư LLMOps/Admin mới thấy thông số kỹ thuật (Tokens, Model ID, Latency, Trace)
  canDeepInspectCitations: boolean;   // Chuyên viên Pháp chế và Admin soi chi tiết từng chunk ID và văn bản gốc
  canExportLegalCitation: boolean;    // Chuyên viên Pháp chế và Quản lý sao chép mẫu căn cứ pháp lý
  canViewDepartmentAudit: boolean;    // Quản lý xem thống kê truy vấn phòng ban
  defaultCategoryId: string;          // Danh mục câu hỏi mẫu ưu tiên theo phòng ban
  roleHighlight: string;              // Điểm nhấn quyền hạn hiển thị trên giao diện
  inputPlaceholder: string;           // Gợi ý ô nhập liệu cá nhân hóa theo chuyên môn
}

export interface MockUser {
  id: string;
  username: string;
  fullName: string;
  role: UserRole;
  department: string;
  avatar: string;
  badge: string;
  description: string;
  privileges: UserPrivileges;
}
