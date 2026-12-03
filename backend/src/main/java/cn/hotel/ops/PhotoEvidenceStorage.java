package cn.hotel.ops;

import java.awt.Color;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.stream.ImageInputStream;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.*;

@Component
class PhotoEvidenceStorage {
    private final Path root;
    PhotoEvidenceStorage(@Value("${ops.storage}") String storage){root=Path.of(storage).toAbsolutePath().normalize();}
    record Photo(byte[] bytes,String hash){}
    Photo sanitize(byte[] input){
        if(input.length==0||input.length>8*1024*1024)throw ApiException.invalid("照片应大于0且不超过8MB");
        BufferedImage decoded;
        try(ImageInputStream stream=ImageIO.createImageInputStream(new ByteArrayInputStream(input))){
            var readers=ImageIO.getImageReaders(stream);if(!readers.hasNext())throw ApiException.invalid("仅接受真实JPEG或PNG照片");ImageReader reader=readers.next();
            try{if(!Set.of("JPEG","PNG").contains(reader.getFormatName().toUpperCase(Locale.ROOT)))throw ApiException.invalid("仅接受真实JPEG或PNG照片");reader.setInput(stream,true,true);long pixels=(long)reader.getWidth(0)*reader.getHeight(0);if(pixels<100||pixels>24_000_000)throw ApiException.invalid("照片像素范围不支持");decoded=reader.read(0);}finally{reader.dispose();}
        }catch(ApiException e){throw e;}catch(IOException|IllegalArgumentException e){throw ApiException.invalid("照片损坏或无法解码");}
        BufferedImage clean=new BufferedImage(decoded.getWidth(),decoded.getHeight(),BufferedImage.TYPE_INT_RGB);var graphics=clean.createGraphics();graphics.setColor(Color.WHITE);graphics.fillRect(0,0,clean.getWidth(),clean.getHeight());graphics.drawImage(decoded,0,0,null);graphics.dispose();
        try{var buffer=new ByteArrayOutputStream();ImageIO.write(clean,"jpg",buffer);byte[] bytes=buffer.toByteArray();return new Photo(bytes,hash(bytes));}catch(IOException e){throw new IllegalStateException(e);}
    }
    String save(UUID tenant,UUID property,UUID id,Photo photo){
        return save(tenant,property,id,photo,"linen");
    }
    String save(UUID tenant,UUID property,UUID id,Photo photo,String category){
        if(!Set.of("linen","cleaning","patrol").contains(category))throw new IllegalArgumentException("Unknown photo category");
        String key=tenant+"/"+property+"/"+category+"/"+id+".jpg";Path target=path(key);
        try{Files.createDirectories(target.getParent());Files.write(target,photo.bytes(),StandardOpenOption.CREATE_NEW);}catch(IOException e){throw new IllegalStateException("Could not store review photo",e);}
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization(){@Override public void afterCompletion(int status){if(status!=STATUS_COMMITTED)try{Files.deleteIfExists(target);}catch(IOException ignored){}}});return key;
    }
    byte[] read(String key,String expectedHash,long expectedSize){try{Path file=path(key);if(!Files.isRegularFile(file))throw ApiException.missing();if(Files.size(file)!=expectedSize)throw ApiException.conflict("照片文件与原凭证不一致，请联系管理员核对");byte[] bytes=Files.readAllBytes(file);if(!hash(bytes).equals(expectedHash))throw ApiException.conflict("照片文件与原凭证不一致，请联系管理员核对");return bytes;}catch(IOException e){throw new IllegalStateException("Could not read review photo",e);}}
    private Path path(String key){Path target=root.resolve(key).normalize();if(!target.startsWith(root))throw new IllegalStateException("Invalid photo path");return target;}
    static String hash(byte[] bytes){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));}catch(Exception e){throw new IllegalStateException(e);}}
}
