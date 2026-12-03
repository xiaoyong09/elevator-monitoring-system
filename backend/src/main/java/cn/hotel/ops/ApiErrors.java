package cn.hotel.ops;

import java.util.Map;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.dao.DataIntegrityViolationException;

@RestControllerAdvice
class ApiErrors {
    private static final Logger log=LoggerFactory.getLogger(ApiErrors.class);
    @ExceptionHandler(ApiException.class)
    ResponseEntity<?> business(ApiException e) { return response(e.status,e.code,e.getMessage()); }
    @ExceptionHandler({MethodArgumentNotValidException.class,HttpMessageNotReadableException.class,MethodArgumentTypeMismatchException.class})
    ResponseEntity<?> validation(Exception e) { return response(400,"INVALID_REQUEST","参数不完整或格式不正确"); }
    @ExceptionHandler(DataIntegrityViolationException.class)
    ResponseEntity<?> constraint(Exception e) { return response(409,"DATA_CONFLICT","关联数据或唯一约束冲突，请刷新后重试"); }
    @ExceptionHandler(org.springframework.web.HttpRequestMethodNotSupportedException.class)
    ResponseEntity<?> method(Exception e) { return response(405,"METHOD_NOT_ALLOWED","该接口不支持此操作方式"); }
    @ExceptionHandler(org.springframework.web.HttpMediaTypeNotSupportedException.class)
    ResponseEntity<?> media(Exception e) { return response(415,"UNSUPPORTED_MEDIA_TYPE","提交的数据类型不支持"); }
    @ExceptionHandler({org.springframework.web.bind.MissingServletRequestParameterException.class,org.springframework.web.bind.MissingRequestHeaderException.class,org.springframework.web.multipart.support.MissingServletRequestPartException.class})
    ResponseEntity<?> missing(Exception e) { return response(400,"INVALID_REQUEST","缺少必要请求参数"); }
    @ExceptionHandler(org.springframework.web.servlet.resource.NoResourceFoundException.class)
    ResponseEntity<?> notFound(Exception e) { return response(404,"NOT_FOUND","接口或资源不存在"); }
    @ExceptionHandler(org.springframework.web.multipart.MaxUploadSizeExceededException.class)
    ResponseEntity<?> tooLarge(Exception e) { return response(413,"UPLOAD_TOO_LARGE","上传内容超过允许大小"); }
    @ExceptionHandler(Exception.class)
    ResponseEntity<?> unexpected(Exception e) {
        String reference=UUID.randomUUID().toString(); log.error("Request failed reference={}",reference,e);
        return ResponseEntity.status(500).body(Map.of("code","INTERNAL_ERROR","message","服务暂时不可用","reference",reference));
    }
    private ResponseEntity<?> response(int status,String code,String message) {
        return ResponseEntity.status(status).body(Map.of("code",code,"message",message,"reference",UUID.randomUUID().toString()));
    }
}
