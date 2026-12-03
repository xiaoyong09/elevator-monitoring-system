package cn.hotel.ops;

public class ApiException extends RuntimeException {
    final int status;
    final String code;
    public ApiException(int status, String code, String message) {
        super(message); this.status = status; this.code = code;
    }
    static ApiException invalid(String message) { return new ApiException(400,"INVALID_REQUEST",message); }
    static ApiException forbidden() { return new ApiException(403,"FORBIDDEN","没有此操作或门店的权限"); }
    static ApiException missing() { return new ApiException(404,"NOT_FOUND","记录不存在或不可访问"); }
    static ApiException conflict(String message) { return new ApiException(409,"CONFLICT",message); }
}
